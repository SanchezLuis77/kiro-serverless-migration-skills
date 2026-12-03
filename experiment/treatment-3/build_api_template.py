"""
build_api_template.py: genera deploy/template-api-complete.yaml a partir del manifiesto de T3.

La versión anterior se escribió a mano y tenía estos defectos:
  - AuthorizationType NONE en todos los métodos: el authorizer del Skill 03 se desplegaba pero no se usaba.
  - Las Lambdas no recibían JWT_SECRET_KEY, TOKENS_TABLE ni S3_BUCKET_ADJUNTOS (los handlers las leen).
  - Rol con dynamodb:* sobre * y parámetros de VPC que no se usaban.

Aquí las rutas públicas salen de `auth_required: false` en el manifiesto (no de una lista escrita a
mano), y el resto de cada módulo queda detrás del authorizer.

Uso:
    python experiment/treatment-3/build_api_template.py            # escribe deploy/template-api-complete.yaml
    python experiment/treatment-3/build_api_template.py --check    # falla si el archivo no está al día
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "migration-manifest.json"
TARGET = HERE / "deploy" / "template-api-complete.yaml"

MODULES = ["auth", "clientes", "servicios", "transacciones", "reportes"]


def pascal(text: str) -> str:
    return "".join(part.capitalize() for part in re.split(r"[^A-Za-z0-9]+", text) if part)


def public_endpoints(manifest: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """(módulo, método, ruta) de cada endpoint con auth_required == false."""
    found = []
    for module in manifest["modules"]:
        for ep in module["endpoints"]:
            if not ep["auth_required"]:
                found.append((module["name"], ep["method"], ep["path"]))
    return found


def segments_under(prefix: str, path: str) -> List[str]:
    """Segmentos de `path` después de `prefix` ('/api/servicios', '/api/servicios/{id}') -> ['{id}']."""
    rest = path[len(prefix):].strip("/")
    return [s for s in rest.split("/") if s]


def render(manifest: Dict[str, Any]) -> str:
    prefixes = {m["name"]: m["url_prefix"] for m in manifest["modules"]}
    public = public_endpoints(manifest)

    out: List[str] = []
    add = out.append

    add("""\
# GENERADO por experiment/treatment-3/build_api_template.py a partir de migration-manifest.json.
# No editar a mano: modifica el generador y vuelve a ejecutarlo.
AWSTemplateFormatVersion: '2010-09-09'
Description: 'API Gateway + 5 Lambdas de negocio con Lambda Authorizer (Skill 03)'

Parameters:
  EnvironmentName:
    Type: String
    Default: 'taller'
    Description: 'Nombre del ambiente. Debe coincidir con el del stack del authorizer.'
  LambdaCodeBucket:
    Type: String
    Description: 'Bucket S3 con los .zip generados por package_lambdas.py'
  JWTSecretKey:
    Type: String
    NoEcho: true
    MinLength: 32
    Description: 'JWT secret: el MISMO que usa el authorizer y que firma los tokens. Sin valor por defecto.'
  UploadsBucketName:
    Type: String
    Default: ''
    Description: 'Bucket de adjuntos (salida BucketName del stack S3). Vacío si no se usan adjuntos.'
  AuthorizerResultTtl:
    Type: Number
    Default: 0
    MinValue: 0
    MaxValue: 3600
    Description: >
      Segundos que API Gateway cachea la decisión del authorizer. 0 = sin caché. Con caché > 0 el
      authorizer del Skill 03 devuelve una política limitada a una sola ruta y el mismo token
      se negaría en otras rutas (defecto conocido, ver test_allow_policy_covers_other_routes).

Resources:
  # ==========================================================================
  # Rol de ejecución: solo lo que los handlers usan
  # ==========================================================================
  LambdaExecutionRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: lambda.amazonaws.com
            Action: 'sts:AssumeRole'
      ManagedPolicyArns:
        - 'arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole'
      Policies:
        - PolicyName: TokenBlacklistAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action:
                  - 'dynamodb:PutItem'
                  - 'dynamodb:GetItem'
                Resource:
                  Fn::ImportValue: !Sub '${EnvironmentName}-TokenBlacklistTableArn'
        - PolicyName: UploadsAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action:
                  - 's3:PutObject'
                  - 's3:GetObject'
                Resource: !Sub 'arn:aws:s3:::${UploadsBucketName}-*/*'
""")

    add("  # ==========================================================================")
    add("  # Lambdas de negocio (una por módulo)")
    add("  # ==========================================================================")
    for name in MODULES:
        res = pascal(name)
        add(f"""\
  {res}Function:
    Type: AWS::Lambda::Function
    Properties:
      FunctionName: !Sub '${{EnvironmentName}}-{name}'
      Runtime: python3.11
      Handler: handler.handler
      Role: !GetAtt LambdaExecutionRole.Arn
      Timeout: 30
      MemorySize: 512
      Code:
        S3Bucket: !Ref LambdaCodeBucket
        S3Key: '{name}.zip'
      Environment:
        Variables:
          ENVIRONMENT: !Ref EnvironmentName
          JWT_SECRET_KEY: !Ref JWTSecretKey
          TOKENS_TABLE:
            Fn::ImportValue: !Sub '${{EnvironmentName}}-TokenBlacklistTableName'
          S3_BUCKET_ADJUNTOS: !Ref UploadsBucketName

  {res}FunctionPermission:
    Type: AWS::Lambda::Permission
    Properties:
      FunctionName: !Ref {res}Function
      Action: 'lambda:InvokeFunction'
      Principal: apigateway.amazonaws.com
      SourceArn: !Sub 'arn:aws:execute-api:${{AWS::Region}}:${{AWS::AccountId}}:${{RestApi}}/*'
""")

    add("""\
  # ==========================================================================
  # API Gateway + authorizer (Skill 03, stack kiro-migration-authorizer)
  # ==========================================================================
  RestApi:
    Type: AWS::ApiGateway::RestApi
    Properties:
      Name: !Sub '${EnvironmentName}-api'
      Description: 'API Gateway para la aplicación migrada a serverless'
      EndpointConfiguration:
        Types:
          - REGIONAL

  JwtAuthorizer:
    Type: AWS::ApiGateway::Authorizer
    Properties:
      Name: !Sub '${EnvironmentName}-jwt-authorizer'
      Type: TOKEN
      RestApiId: !Ref RestApi
      IdentitySource: method.request.header.Authorization
      AuthorizerResultTtlInSeconds: !Ref AuthorizerResultTtl
      AuthorizerUri:
        Fn::Sub:
          - 'arn:aws:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${AuthorizerArn}/invocations'
          - AuthorizerArn:
              Fn::ImportValue: !Sub '${EnvironmentName}-AuthorizerFunctionArn'

  AuthorizerInvokePermission:
    Type: AWS::Lambda::Permission
    Properties:
      FunctionName:
        Fn::ImportValue: !Sub '${EnvironmentName}-AuthorizerFunctionArn'
      Action: 'lambda:InvokeFunction'
      Principal: apigateway.amazonaws.com
      SourceArn: !Sub 'arn:aws:execute-api:${AWS::Region}:${AWS::AccountId}:${RestApi}/authorizers/${JwtAuthorizer}'

  ApiResource:
    Type: AWS::ApiGateway::Resource
    Properties:
      RestApiId: !Ref RestApi
      ParentId: !GetAtt RestApi.RootResourceId
      PathPart: 'api'
""")

    method_ids: List[str] = []
    resource_ids: Dict[Tuple[str, ...], str] = {}

    for name in MODULES:
        res = pascal(name)
        prefix = prefixes[name]
        add(f"""\
  {res}Resource:
    Type: AWS::ApiGateway::Resource
    Properties:
      RestApiId: !Ref RestApi
      ParentId: !Ref ApiResource
      PathPart: '{prefix.rsplit('/', 1)[-1]}'

  {res}ProxyResource:
    Type: AWS::ApiGateway::Resource
    Properties:
      RestApiId: !Ref RestApi
      ParentId: !Ref {res}Resource
      PathPart: '{{proxy+}}'

  {res}ProxyMethod:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref RestApi
      ResourceId: !Ref {res}ProxyResource
      HttpMethod: ANY
      AuthorizationType: CUSTOM
      AuthorizerId: !Ref JwtAuthorizer
      Integration:
        Type: AWS_PROXY
        IntegrationHttpMethod: POST
        Uri: !Sub 'arn:aws:apigateway:${{AWS::Region}}:lambda:path/2015-03-31/functions/${{{res}Function.Arn}}/invocations'
""")
        method_ids.append(f"{res}ProxyMethod")
        resource_ids[(name,)] = f"{res}Resource"

    add("  # ==========================================================================")
    add("  # Rutas públicas (auth_required=false en el manifiesto): sin authorizer")
    add("  # Una ruta explícita tiene prioridad sobre {proxy+} en API Gateway.")
    add("  # ==========================================================================")

    for module, method, path in public:
        res = pascal(module)
        segs = segments_under(prefixes[module], path)
        parent = resource_ids[(module,)]
        key: Tuple[str, ...] = (module,)
        for seg in segs:
            key = key + (seg,)
            if key not in resource_ids:
                logical = res + "".join(pascal(s.strip("{}")) + ("Param" if s.startswith("{") else "") for s in key[1:]) + "Resource"
                add(f"""\
  {logical}:
    Type: AWS::ApiGateway::Resource
    Properties:
      RestApiId: !Ref RestApi
      ParentId: !Ref {parent}
      PathPart: '{seg}'
""")
                resource_ids[key] = logical
            parent = resource_ids[key]
        method_logical = f"{res}{method.capitalize()}" + "".join(
            pascal(s.strip("{}")) + ("Param" if s.startswith("{") else "") for s in segs) + "PublicMethod"
        request_params = ""
        params = [s.strip("{}") for s in segs if s.startswith("{")]
        if params:
            request_params = "      RequestParameters:\n" + "".join(
                f"        method.request.path.{p}: true\n" for p in params)
        add(f"""\
  {method_logical}:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref RestApi
      ResourceId: !Ref {parent}
      HttpMethod: {method}
      AuthorizationType: NONE
{request_params}      Integration:
        Type: AWS_PROXY
        IntegrationHttpMethod: POST
        Uri: !Sub 'arn:aws:apigateway:${{AWS::Region}}:lambda:path/2015-03-31/functions/${{{res}Function.Arn}}/invocations'
""")
        method_ids.append(method_logical)

    deps = "\n".join(f"      - {m}" for m in method_ids)
    add(f"""\
  # ==========================================================================
  # Despliegue (crea el stage 'prod')
  # ==========================================================================
  ApiDeployment:
    Type: AWS::ApiGateway::Deployment
    DependsOn:
{deps}
    Properties:
      RestApiId: !Ref RestApi
      StageName: 'prod'

Outputs:
  ApiUrl:
    Description: 'URL del API Gateway'
    Value: !Sub 'https://${{RestApi}}.execute-api.${{AWS::Region}}.amazonaws.com/prod'
    Export:
      Name: !Sub '${{EnvironmentName}}-ApiUrl'""")
    for name in MODULES:
        res = pascal(name)
        add(f"""\
  {res}FunctionArn:
    Value: !GetAtt {res}Function.Arn""")
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="Falla si deploy/template-api-complete.yaml no está al día")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    rendered = render(manifest)
    if args.check:
        current = TARGET.read_text(encoding="utf-8").replace("\r\n", "\n") if TARGET.exists() else ""
        if current != rendered:
            print("deploy/template-api-complete.yaml está desactualizado: ejecuta build_api_template.py")
            return 1
        print("deploy/template-api-complete.yaml está al día")
        return 0
    TARGET.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"escrito {TARGET.relative_to(HERE.parent.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
