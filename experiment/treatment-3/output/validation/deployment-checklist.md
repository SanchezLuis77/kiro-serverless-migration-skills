# Deployment Checklist

Fecha de generación: 2026-12-22

> ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.

---

## Pre-Deployment Validation

- [x] All templates pass cfn-lint
- [ ] Las brechas `sin_automatizar` están listadas con su motivo en gap-coverage.json (las que exigen una decisión humana se indican allí)
- [x] Cobertura del 100 % de los endpoints de despliegue directo (el endpoint con transformación arquitectónica se cuenta aparte)
- [ ] AWS CLI configured with valid credentials
- [ ] SAM CLI installed (for Lambda deployment)
- [ ] IAM permissions verified

---

## Deployment Sequence

### Phase 1: Persistence (Skill 02)

```bash
cd serverless-output/persistence

# Deploy VPC
aws cloudformation deploy \
  --template-file template-vpc.yaml \
  --stack-name migration-vpc-stack \
  --capabilities CAPABILITY_IAM

# Deploy RDS
aws cloudformation deploy \
  --template-file template-rds.yaml \
  --stack-name migration-rds-stack \
  --capabilities CAPABILITY_IAM
```

- [ ] VPC stack deployed successfully
- [ ] RDS stack deployed successfully
- [ ] RDS Proxy endpoint verified

---

### Phase 2: Strangler Fig (Skill 03)

```bash
cd serverless-output/strangler
ENVIRONMENT=dev
AWS_REGION=us-east-1

# Antes: guarda el secreto JWT en SSM (ver DEPLOYMENT_GUIDE.md de este Skill)

# Authorizer y tabla de revocación
sam deploy \
  --template-file template-authorizer.yaml \
  --stack-name "$ENVIRONMENT-authorizer" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \
        --query Parameter.Value --output text --region "$AWS_REGION") \
  --region "$AWS_REGION"

# API Gateway, fase 0
sam deploy \
  --template-file template-api-gateway.yaml \
  --stack-name "$ENVIRONMENT-api" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      ApiStageName=prod \
      MonolithURL=<URL_DE_TU_MONOLITO> \
  --region "$AWS_REGION"
```

- [ ] Authorizer stack deployed (exports AuthorizerFunctionArn)
- [ ] API Gateway (phase 0) deployed
- [ ] API Gateway URL obtained
- [ ] Phases 1 to N deployed following strangler/DEPLOYMENT_GUIDE.md

---

### Phase 3: Uploads (Skill 04)

```bash
cd serverless-output/uploads
ENVIRONMENT=dev

# Bucket de S3
aws cloudformation deploy \
  --template-file template-s3.yaml \
  --stack-name upload-s3-stack \
  --parameter-overrides Environment=dev \
  --capabilities CAPABILITY_IAM

# ARN del authorizer del Skill 03 (mismo ENVIRONMENT de la fase 2)
AUTHORIZER_ARN=$(aws cloudformation describe-stacks \
  --stack-name "$ENVIRONMENT-authorizer" \
  --query "Stacks[0].Outputs[?OutputKey=='AuthorizerFunctionArn'].OutputValue" \
  --output text)

# Función de POST prefirmado
sam build --template-file template-presigned-lambda.yaml
sam deploy \
  --stack-name upload-lambda-stack \
  --parameter-overrides \
      Environment=dev \
      BucketStackName=upload-s3-stack \
      AuthorizerFunctionArn=$AUTHORIZER_ARN \
  --capabilities CAPABILITY_IAM \
  --resolve-s3
```

- [ ] S3 bucket deployed
- [ ] CORS configuration verified
- [ ] Presigned URL Lambda deployed
- [ ] Presigned URL endpoint tested


---

## Post-Deployment Tests

- [ ] Smoke test: GET /health responds 200
- [ ] Auth test: POST /api/auth/login returns JWT
- [ ] Query test: GET /api/clientes with JWT returns data
- [ ] Upload test: GET /upload-url (with the JWT in the Authorization header) returns presigned URL
- [ ] E2E test: Complete flow (auth → query → upload)

---

## Monitoring Setup

- [ ] CloudWatch Logs configured for all Lambdas
- [ ] CloudWatch Dashboard created
- [ ] SNS alerts configured (optional)
- [ ] X-Ray tracing enabled (optional)

---

**Next Steps:**
1. Review this checklist
2. Execute deployment commands in order
3. Run post-deployment tests
4. Monitor CloudWatch for errors
