# Deployment Checklist

**Generated:** 2026-12-03 16:42:22 UTC

---

## Pre-Deployment Validation

- [x] All templates have valid syntax
- [x] All critical anti-patterns resolved
- [x] 100% endpoint coverage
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

# Deploy DynamoDB
aws cloudformation deploy \
  --template-file template-authorizer.yaml \
  --stack-name migration-dynamodb-stack

# Build and deploy Lambda Authorizer + API Gateway
sam build
sam deploy --guided
```

- [ ] DynamoDB stack deployed
- [ ] Lambda Authorizer deployed
- [ ] API Gateway deployed
- [ ] API Gateway URL obtained

---

### Phase 3: Uploads (Skill 04)

```bash
cd serverless-output/uploads

# Deploy S3
aws cloudformation deploy \
  --template-file template-s3.yaml \
  --stack-name migration-s3-stack

# Build and deploy presigned URL Lambda
sam build
sam deploy --guided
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
- [ ] Upload test: POST /upload-url returns presigned URL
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