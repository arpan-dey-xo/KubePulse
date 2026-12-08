import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import deployer
import dockerfile_generator
import monitor
import report
import repository


class RepositoryTests(unittest.TestCase):
    def test_detect_stack_nodejs(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            (app_dir / "package.json").write_text('{"name": "demo"}', encoding="utf-8")
            self.assertEqual(repository.detect_stack(app_dir), "Node.js")

    def test_detect_stack_flask_from_requirements_and_py(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            (app_dir / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
            self.assertEqual(repository.detect_stack(app_dir), "Flask")

        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            (app_dir / "app.py").write_text("from flask import Flask\n", encoding="utf-8")
            self.assertEqual(repository.detect_stack(app_dir), "Flask")

    def test_detect_stack_ignores_venv(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            venv_dir = app_dir / ".venv"
            venv_dir.mkdir()
            (venv_dir / "fake.py").write_text("from flask import Flask\n", encoding="utf-8")
            self.assertEqual(repository.detect_stack(app_dir), "Unsupported application")

    def test_detect_stack_ambiguous(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            (app_dir / "package.json").write_text("{}", encoding="utf-8")
            (app_dir / "requirements.txt").write_text("flask\n", encoding="utf-8")
            self.assertTrue(repository.detect_stack(app_dir).startswith("Ambiguous"))

    def test_clone_repository_rejects_non_github(self):
        with self.assertRaises(ValueError):
            repository.clone_repository("https://gitlab.com/user/repo")

    def test_clone_repository_pulls_existing_git_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            fake_repo = fake_root / "samples" / "owner-demo"
            (fake_repo / ".git").mkdir(parents=True)

            with patch.object(repository, "__file__", str(fake_root / "src" / "repository.py")):
                with patch.object(repository.subprocess, "run") as mock_run:
                    result = repository.clone_repository("https://github.com/owner/demo")

            self.assertEqual(result, fake_repo)
            mock_run.assert_called_once_with(
                ["git", "-C", str(fake_repo), "pull", "--ff-only"],
                check=True,
            )


class DockerfileGeneratorTests(unittest.TestCase):
    def test_generate_node_dockerfile(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            path = dockerfile_generator.generate_dockerfile(app_dir, "Node.js")
            content = path.read_text(encoding="utf-8")
            self.assertIn("FROM node:22-alpine", content)
            self.assertIn("EXPOSE 3000", content)

    def test_generate_flask_dockerfile_without_requirements(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            (app_dir / "main.py").write_text("from flask import Flask\n", encoding="utf-8")
            path = dockerfile_generator.generate_dockerfile(app_dir, "Flask")
            content = path.read_text(encoding="utf-8")
            self.assertIn("RUN pip install --no-cache-dir flask", content)
            self.assertIn('CMD ["python", "main.py"]', content)


class DeployerTests(unittest.TestCase):
    def test_get_app_name_sanitizes_and_truncates(self):
        long_name = "My_Very_Long_Application_Name_That_Exceeds_Sixty_Three_Characters_Total"
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp) / long_name
            app_dir.mkdir()
            sanitized = deployer.get_app_name(app_dir)
            self.assertLessEqual(len(sanitized), 63)
            self.assertRegex(sanitized, r"^[a-z0-9][a-z0-9-]*[a-z0-9]$")

    def test_render_manifest_clusterip_and_nodeport(self):
        clusterip = deployer.render_kubernetes_manifest(
            "hello-node", "kubepulse/hello-node:latest", 3000
        )
        self.assertIn("type: ClusterIP", clusterip)
        self.assertNotIn("nodePort:", clusterip)

        nodeport = deployer.render_kubernetes_manifest(
            "hello-node",
            "kubepulse/hello-node:latest",
            3000,
            replicas=2,
            service_type="NodePort",
            node_port=30080,
        )
        self.assertIn("type: NodePort", nodeport)
        self.assertIn("nodePort: 30080", nodeport)

    def test_render_manifest_rejects_invalid_nodeport(self):
        with self.assertRaises(ValueError):
            deployer.render_kubernetes_manifest(
                "hello-node",
                "kubepulse/hello-node:latest",
                3000,
                service_type="NodePort",
                node_port=80,
            )

    def test_detect_runtime_prefers_k3s_when_present(self):
        with patch.object(
            deployer.shutil,
            "which",
            side_effect=lambda cmd: "/usr/local/bin/k3s" if cmd == "k3s" else None,
        ):
            self.assertEqual(deployer.detect_runtime("auto"), "k3s")

        with patch.object(
            deployer.shutil,
            "which",
            side_effect=lambda cmd: "/usr/bin/minikube" if cmd == "minikube" else None,
        ):
            self.assertEqual(deployer.detect_runtime("auto"), "minikube")


class MonitorAndReportTests(unittest.TestCase):
    def test_query_prometheus_url_encodes_promql(self):
        fake_resp = MagicMock()
        fake_resp.read.return_value = json.dumps(
            {"status": "success", "data": {"result": [{"value": [1, "2"]}]}}
        ).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp

        with patch.object(monitor.urllib.request, "urlopen", return_value=fake_resp) as mock_open:
            result = monitor.query_prometheus('kube_pod_status_phase{pod=~"demo-.*",phase="Running"}')

        called_url = mock_open.call_args[0][0]
        self.assertNotIn("{", called_url)
        self.assertNotIn('"', called_url)
        self.assertEqual(result[0]["value"][1], "2")

    def test_generate_health_report_healthy_and_save(self):
        with patch.object(monitor, "start_prometheus_port_forward"), patch.object(
            monitor, "stop_prometheus_port_forward"
        ) as mock_stop, patch.object(
            monitor, "get_deployment_health", return_value=2
        ), patch.object(
            monitor, "get_pod_health", return_value=2
        ), patch.object(
            monitor, "get_cpu_usage", return_value=0.00123
        ):
            health = monitor.generate_health_report("hello-node", expected_replicas=2)

        mock_stop.assert_called_once()
        self.assertEqual(health["status"], "Healthy")
        self.assertEqual(health["cpu_cores_used"], 0.00123)

        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            with patch.object(report, "__file__", str(fake_root / "src" / "report.py")):
                saved_path = report.save_report(health)
                self.assertTrue(saved_path.is_file())
                loaded = json.loads(saved_path.read_text(encoding="utf-8"))
                self.assertEqual(loaded["deployment"], "hello-node")


if __name__ == "__main__":
    unittest.main()
