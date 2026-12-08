apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{APP_NAME}}
spec:
  replicas: {{REPLICAS}}
  selector:
    matchLabels:
      app: {{APP_NAME}}
  template:
    metadata:
      labels:
        app: {{APP_NAME}}
    spec:
      containers:
        - name: {{APP_NAME}}
          image: {{IMAGE_NAME}}
          imagePullPolicy: Never
          ports:
            - containerPort: {{CONTAINER_PORT}}
          resources:
            requests:
              cpu: 50m
              memory: 64Mi
            limits:
              cpu: 250m
              memory: 256Mi
---
apiVersion: v1
kind: Service
metadata:
  name: {{APP_NAME}}
spec:
  selector:
    app: {{APP_NAME}}
  ports:
    - port: 80
      targetPort: {{CONTAINER_PORT}}{{NODE_PORT_BLOCK}}
  type: {{SERVICE_TYPE}}
