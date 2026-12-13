"""Deploy UnderCover to AWS, check what's there, or remove it.

    uv run --env-file .env deploy/aws_deploy.py up [--seed] [--yes]
    uv run --env-file .env deploy/aws_deploy.py status
    uv run --env-file .env deploy/aws_deploy.py down [--bootstrap]

The app and the context layer go on Lambda. The AgentCore Gateway gets both as targets,
with a Cedar Policy that refuses payments over $1,000. The claim agent and the Copilot
go on AgentCore Runtime (through the AgentCore CLI and agentcore/), each with its own
Memory.
`up` creates what's missing and updates what's there, so it's safe to run again.

It needs AWS credentials, uv, npm, the AgentCore CLI (`agentcore`) and these in .env:
OPENROUTER_API_KEY, DATABASE_URL (the session pooler, port 5432), VITE_SUPABASE_URL,
VITE_SUPABASE_PUBLISHABLE_KEY and UNDERCOVER_API_KEY. MODEL_NAME and
MODEL_REQUESTS_PER_MINUTE are optional.

Adapted from the deployment labs and helper module of Ed Donner's AI FDE course.
"""

import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import boto3
import requests
from dotenv import dotenv_values, set_key, unset_key

REPO = Path(__file__).resolve().parent.parent
BUILD = REPO / "build"
AGENTCORE_JSON = REPO / "agentcore" / "agentcore.json"
LOCAL_ENV = REPO / "agentcore" / ".env.local"

APP_FUNCTION = "undercover-app"
APP_ROLE_NAME = "undercover-app-role"
CONTEXT_FUNCTION = "undercover-context"
CONTEXT_ROLE_NAME = "undercover-context-role"
GATEWAY_ROLE_NAME = "undercover-gateway-role"
GATEWAY_NAME = "undercover-gateway"
APP_TARGET = "undercover-app"
CONTEXT_TARGET = "undercover-context"
KEY_PROVIDER_NAME = "undercover-app-key"
ENGINE_NAME = "undercover_policy_engine"
AGENT_MEMORY = "undercover_memory"
COPILOT_MEMORY = "undercover_copilot_memory"
STACK_NAME = "AgentCore-undercover-default"
AGENT_RUNTIME = "undercover_default_agent"
COPILOT_RUNTIME = "undercover_default_copilot"
RUNTIME_LOGS = "/aws/bedrock-agentcore/runtimes/undercover_default_"
PROJECT_TAG = {"project": "undercover"}
LOG_DAYS = 7
WAIT_SECONDS = 15 * 60
RUNTIME_SETTINGS = ("UNDERCOVER_AGENT_RUNTIME", "UNDERCOVER_COPILOT_RUNTIME")

REQUIRED = [
    "OPENROUTER_API_KEY",
    "DATABASE_URL",
    "VITE_SUPABASE_URL",
    "VITE_SUPABASE_PUBLISHABLE_KEY",
    "UNDERCOVER_API_KEY",
]
OPTIONAL = ["MODEL_NAME", "MODEL_REQUESTS_PER_MINUTE"]
# What deploy writes to agentcore/.env.local for the runtimes, beside the secrets
SETTINGS = [
    "UNDERCOVER_API",
    "UNDERCOVER_GATEWAY_URL",
    "UNDERCOVER_MEMORY_ID",
    "UNDERCOVER_COPILOT_MEMORY_ID",
    *OPTIONAL,
]

session = boto3.Session()
region = session.region_name
account = ""
lambda_client = session.client("lambda")
iam = session.client("iam")
logs = session.client("logs")
control = session.client("bedrock-agentcore-control")
data_plane = session.client("bedrock-agentcore")
cloudformation = session.client("cloudformation")
kms = session.client("kms")


def run(*command):
    """Run a command in the repo, and stop if it fails."""
    print(f"$ {' '.join(command)}")
    subprocess.run(command, cwd=REPO, check=True)  # noqa: S603


def pages(client, operation, key, **arguments):
    """Every item of a paginated call."""
    paginator = client.get_paginator(operation)
    return [item for page in paginator.paginate(**arguments) for item in page[key]]


def wait_for(get_resource, label):
    """Wait until a resource is ready, and stop if it fails or takes too long."""
    deadline = time.monotonic() + WAIT_SECONDS
    while (resource := get_resource())["status"] in (
        "CREATING",
        "UPDATING",
        "SYNCHRONIZING",
    ):
        if time.monotonic() > deadline:
            raise TimeoutError(f"{label}: still {resource['status']}")
        time.sleep(3)
    status = resource["status"]
    print(f"{label}: {status}")
    if status not in ("READY", "ACTIVE"):
        reasons = resource.get("statusReasons") or resource.get("failureReason")
        raise RuntimeError(f"{label}: {status}: {reasons}")
    return resource


def wait_until_gone(find, label):
    """Wait until nothing is found, and stop if that takes too long."""
    deadline = time.monotonic() + WAIT_SECONDS
    while find():
        if time.monotonic() > deadline:
            raise TimeoutError(f"{label}: still there")
        time.sleep(3)


# The app and the context layer on Lambda


def package(name, group, folders):
    """Zip folders of the repo with a dependency group's packages, built for Lambda."""
    folder = BUILD / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    requirements = str(BUILD / f"{name}-requirements.txt")
    run(
        "uv",
        "export",
        "--only-group",
        group,
        "--no-hashes",
        "--no-emit-project",
        "--quiet",
        "--output-file",
        requirements,
    )
    run(
        "uv",
        "pip",
        "install",
        "--quiet",
        "--target",
        str(folder),
        "--python-platform",
        "x86_64-manylinux2014",
        "--python-version",
        "3.12",
        "--only-binary",
        ":all:",
        "-r",
        requirements,
    )
    for source in folders:
        ignore = shutil.ignore_patterns("tests", "__pycache__")
        shutil.copytree(REPO / source, folder / source, ignore=ignore)
    zip_path = Path(shutil.make_archive(str(folder), "zip", folder))
    size = zip_path.stat().st_size / 1_000_000
    print(f"{zip_path.name}: {size:.1f} MB (Lambda takes up to 50 MB)")
    return zip_path


def make_role(name, service, description, source_arn=None):
    """A role that one AWS service may take, made the first time."""
    trust = {
        "Effect": "Allow",
        "Principal": {"Service": service},
        "Action": "sts:AssumeRole",
    }
    if source_arn:
        trust["Condition"] = {
            "StringEquals": {"aws:SourceAccount": account},
            "ArnLike": {"aws:SourceArn": source_arn},
        }
    try:
        return iam.create_role(
            RoleName=name,
            AssumeRolePolicyDocument=json.dumps(
                {"Version": "2012-10-17", "Statement": [trust]}
            ),
            Description=description,
            Tags=[{"Key": key, "Value": value} for key, value in PROJECT_TAG.items()],
        )["Role"]
    except iam.exceptions.EntityAlreadyExistsException:
        return iam.get_role(RoleName=name)["Role"]


def allow(role_name, policy_name, *statements):
    """Put an inline policy on a role."""
    iam.put_role_policy(
        RoleName=role_name,
        PolicyName=policy_name,
        PolicyDocument=json.dumps(
            {"Version": "2012-10-17", "Statement": list(statements)}
        ),
    )


def deploy_function(name, role_name, zip_path, settings):
    """Create or update a function, its log group and a role that only writes logs."""
    log_group = f"/aws/lambda/{name}"
    with contextlib.suppress(logs.exceptions.ResourceAlreadyExistsException):
        logs.create_log_group(logGroupName=log_group)
    logs.put_retention_policy(logGroupName=log_group, retentionInDays=LOG_DAYS)
    role = make_role(
        role_name, "lambda.amazonaws.com", f"The role {name} runs as on Lambda"
    )
    allow(
        role_name,
        f"{role_name}-logging",
        {
            "Effect": "Allow",
            "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
            "Resource": f"arn:aws:logs:{region}:{account}:log-group:{log_group}:*",
        },
    )
    code = zip_path.read_bytes()
    try:
        lambda_client.get_function(FunctionName=name)
    except lambda_client.exceptions.ResourceNotFoundException:
        for _ in range(10):
            try:
                lambda_client.create_function(
                    FunctionName=name,
                    Role=role["Arn"],
                    Code={"ZipFile": code},
                    Tags=PROJECT_TAG,
                    **settings,
                )
                break
            except lambda_client.exceptions.InvalidParameterValueException as error:
                if "role" not in str(error).lower():
                    raise
                print("Waiting for the new role to reach Lambda")
                time.sleep(3)
        else:
            raise RuntimeError(f"Lambda could not use the role {role_name}")
        lambda_client.get_waiter("function_active_v2").wait(FunctionName=name)
    else:
        lambda_client.update_function_code(FunctionName=name, ZipFile=code)
        lambda_client.get_waiter("function_updated_v2").wait(FunctionName=name)
        lambda_client.update_function_configuration(
            FunctionName=name, Role=role["Arn"], **settings
        )
        lambda_client.get_waiter("function_updated_v2").wait(FunctionName=name)
    print(f"Deployed function {name}")


def function_url(name, auth_type):
    """The function's URL, made the first time."""
    try:
        url = lambda_client.create_function_url_config(
            FunctionName=name, AuthType=auth_type
        )
    except lambda_client.exceptions.ResourceConflictException:
        url = lambda_client.get_function_url_config(FunctionName=name)
    return url["FunctionUrl"].rstrip("/")


def current_runtimes():
    """The runtimes the deployed app already uses, so an update keeps it connected."""
    try:
        app = lambda_client.get_function_configuration(FunctionName=APP_FUNCTION)
    except lambda_client.exceptions.ResourceNotFoundException:
        return {}
    variables = app.get("Environment", {}).get("Variables", {})
    return {name: variables[name] for name in RUNTIME_SETTINGS if name in variables}


def deploy_app(environment):
    """The backend and the dashboard on Lambda, behind a public Function URL."""
    run("npm", "run", "build")
    zip_path = package("lambda", "server", ["backend", "data", "dashboard/dist"])
    deploy_function(
        APP_FUNCTION,
        APP_ROLE_NAME,
        zip_path,
        {
            "Runtime": "python3.12",
            "Handler": "backend.main.handler",
            "Timeout": 30,
            "MemorySize": 1024,
            "Environment": {"Variables": environment | current_runtimes()},
        },
    )
    url = function_url(APP_FUNCTION, "NONE")
    # Public on purpose: the app checks the handler's sign-in or the agent's key itself
    for statement in [
        {
            "StatementId": "public-url",
            "Action": "lambda:InvokeFunctionUrl",
            "FunctionUrlAuthType": "NONE",
        },
        {
            "StatementId": "public-invoke",
            "Action": "lambda:InvokeFunction",
            "InvokedViaFunctionUrl": True,
        },
    ]:
        with contextlib.suppress(lambda_client.exceptions.ResourceConflictException):
            lambda_client.add_permission(
                FunctionName=APP_FUNCTION, Principal="*", **statement
            )
    return url


def deploy_context():
    """The context layer on Lambda, behind a Function URL that needs IAM."""
    zip_path = package("context", "context", ["context"])
    deploy_function(
        CONTEXT_FUNCTION,
        CONTEXT_ROLE_NAME,
        zip_path,
        {
            "Runtime": "python3.12",
            "Handler": "context.server.handler",
            "Timeout": 30,
            "MemorySize": 512,
        },
    )
    return function_url(CONTEXT_FUNCTION, "AWS_IAM")


# The Gateway, its targets and its Policy


def find_gateways():
    found = pages(control, "list_gateways", "items")
    return [g for g in found if g["name"] == GATEWAY_NAME]


def find_targets(gateway_id):
    return pages(control, "list_gateway_targets", "items", gatewayIdentifier=gateway_id)


def find_engines():
    found = pages(control, "list_policy_engines", "policyEngines")
    return [e for e in found if e["name"] == ENGINE_NAME]


def find_policies(engine_id):
    return pages(control, "list_policies", "policies", policyEngineId=engine_id)


def find_key_providers():
    found = pages(control, "list_api_key_credential_providers", "credentialProviders")
    return [p["name"] for p in found if p["name"] == KEY_PROVIDER_NAME]


def put_key_provider(api_key):
    """The app's API key in AgentCore Identity, for the Gateway to send."""
    if find_key_providers():
        control.update_api_key_credential_provider(
            name=KEY_PROVIDER_NAME, apiKey=api_key
        )
    else:
        control.create_api_key_credential_provider(
            name=KEY_PROVIDER_NAME, apiKey=api_key, tags=PROJECT_TAG
        )
    return control.get_api_key_credential_provider(name=KEY_PROVIDER_NAME)


def make_gateway_role(provider):
    """The Gateway's role: it fetches the app's key and invokes the context layer."""
    prefix = f"arn:aws:bedrock-agentcore:{region}:{account}"
    role = make_role(
        GATEWAY_ROLE_NAME,
        "bedrock-agentcore.amazonaws.com",
        "The role the UnderCover gateway runs as",
        f"{prefix}:gateway/{GATEWAY_NAME}-*",
    )
    provider_arn = provider["credentialProviderArn"]
    directory = f"{prefix}:workload-identity-directory/default"
    identity = [directory, f"{directory}/workload-identity/{GATEWAY_NAME}-*"]
    vault = provider_arn.split("/apikeycredentialprovider/")[0]
    allow(
        GATEWAY_ROLE_NAME,
        "undercover-gateway-api-key",
        {
            "Effect": "Allow",
            "Action": "bedrock-agentcore:GetWorkloadAccessToken",
            "Resource": identity,
        },
        {
            "Effect": "Allow",
            "Action": "bedrock-agentcore:GetResourceApiKey",
            "Resource": [provider_arn, vault, *identity],
        },
        {
            "Effect": "Allow",
            "Action": "secretsmanager:GetSecretValue",
            "Resource": provider["apiKeySecretArn"]["secretArn"],
        },
    )
    context_arn = lambda_client.get_function(FunctionName=CONTEXT_FUNCTION)[
        "Configuration"
    ]["FunctionArn"]
    allow(
        GATEWAY_ROLE_NAME,
        "undercover-gateway-context",
        {
            "Effect": "Allow",
            "Action": ["lambda:InvokeFunctionUrl", "lambda:InvokeFunction"],
            "Resource": context_arn,
        },
    )
    return role


def gateway_settings(role):
    return {
        "name": GATEWAY_NAME,
        "description": "UnderCover's systems as tools for the claim agent",
        "roleArn": role["Arn"],
        "protocolType": "MCP",
        "authorizerType": "AWS_IAM",
    }


def make_gateway(role):
    """The Gateway, made the first time."""
    existing = find_gateways()
    if existing:
        gateway_id = existing[0]["gatewayId"]
    else:
        for _ in range(10):
            try:
                gateway_id = control.create_gateway(
                    tags=PROJECT_TAG, **gateway_settings(role)
                )["gatewayId"]
                break
            except control.exceptions.ValidationException as error:
                if "role" not in str(error).lower():
                    raise
                print("Waiting for the new role to reach AgentCore")
                time.sleep(3)
        else:
            raise RuntimeError("AgentCore could not use the Gateway's role")
    return wait_for(
        lambda: control.get_gateway(gatewayIdentifier=gateway_id), "Gateway"
    )


def put_target(gateway_id, settings):
    """Create or update a target, trying again until the Gateway's role is usable."""
    name = settings["name"]
    for _ in range(20):
        existing = [t for t in find_targets(gateway_id) if t["name"] == name]
        if existing:
            target_id = existing[0]["targetId"]
            control.update_gateway_target(
                gatewayIdentifier=gateway_id, targetId=target_id, **settings
            )
        else:
            target_id = control.create_gateway_target(
                gatewayIdentifier=gateway_id, **settings
            )["targetId"]
        try:
            return wait_for(
                lambda target_id=target_id: control.get_gateway_target(
                    gatewayIdentifier=gateway_id, targetId=target_id
                ),
                f"Target {name}",
            )
        except RuntimeError as error:
            if "role" not in str(error) and "Authorization" not in str(error):
                raise
            print("Waiting for the Gateway's role to reach AgentCore")
            time.sleep(10)
    raise RuntimeError(f"Target {name} could not use the Gateway's role")


def agent_api(app_url, api_key):
    """The app's API document for the claim agent, with the app as its server."""
    url, headers = f"{app_url}/api/agent/openapi.json", {"X-API-Key": api_key}
    response = requests.get(url, headers=headers, timeout=60)
    for _ in range(4):
        if response.ok:
            break
        time.sleep(3)
        response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()
    return response.json() | {"servers": [{"url": app_url}]}


def put_targets(gateway_id, app_url, context_url, provider, api_key):
    """The app's operations for the claim agent, and the context layer's tools."""
    put_target(
        gateway_id,
        {
            "name": APP_TARGET,
            "description": "The UnderCover app's routes for the claim agent",
            "targetConfiguration": {
                "mcp": {
                    "openApiSchema": {
                        "inlinePayload": json.dumps(agent_api(app_url, api_key))
                    }
                }
            },
            "credentialProviderConfigurations": [
                {
                    "credentialProviderType": "API_KEY",
                    "credentialProvider": {
                        "apiKeyCredentialProvider": {
                            "providerArn": provider["credentialProviderArn"],
                            "credentialParameterName": "X-API-Key",
                            "credentialLocation": "HEADER",
                        }
                    },
                }
            ],
        },
    )
    put_target(
        gateway_id,
        {
            "name": CONTEXT_TARGET,
            "description": "UnderCover's definitions, plans, rules and documents",
            "targetConfiguration": {
                "mcp": {"mcpServer": {"endpoint": f"{context_url}/mcp"}}
            },
            "credentialProviderConfigurations": [
                {
                    "credentialProviderType": "GATEWAY_IAM_ROLE",
                    "credentialProvider": {
                        "iamCredentialProvider": {"service": "lambda", "region": region}
                    },
                }
            ],
        },
    )


def cedar_policies(gateway_arn):
    """A permit for each target's tools, and a forbid on payments over $1,000."""
    resource = f'resource == AgentCore::Gateway::"{gateway_arn}"'

    def permit(target):
        return (
            f"permit(principal is AgentCore::IamEntity, "
            f'action in AgentCore::Action::"{target}", {resource});'
        )

    return {
        "undercover_allow_app_tools": permit(APP_TARGET),
        "undercover_allow_context_tools": permit(CONTEXT_TARGET),
        "undercover_payment_limit": (
            f"forbid(principal is AgentCore::IamEntity, "
            f'action == AgentCore::Action::"{APP_TARGET}___pay_claim", {resource}) '
            'when { context.input.amount.greaterThan(decimal("1000.00")) };'
        ),
    }


def put_policy(engine_id, name, statement, policy_id=None):
    """Create a policy, or update it if its statement changed or its update failed."""
    definition = {"cedar": {"statement": statement}}
    # As the course does: AgentCore's findings don't block these policies
    settings = {"validationMode": "IGNORE_ALL_FINDINGS", "definition": definition}

    def get_policy():
        return control.get_policy(policyEngineId=engine_id, policyId=policy_id)

    if policy_id and get_policy()["status"] == "CREATE_FAILED":
        # It never took effect, so replacing it leaves no gap in the rules
        control.delete_policy(policyEngineId=engine_id, policyId=policy_id)
        wait_until_gone(
            lambda: [p for p in find_policies(engine_id) if p["name"] == name],
            f"Policy {name}",
        )
        policy_id = None
    if not policy_id:
        policy_id = control.create_policy(
            policyEngineId=engine_id, name=name, **settings
        )["policyId"]
    else:
        policy = get_policy()
        if policy["status"] != "ACTIVE" or policy["definition"] != definition:
            control.update_policy(
                policyEngineId=engine_id, policyId=policy_id, **settings
            )
    wait_for(get_policy, f"Policy {name}")


def enforce_policy(gateway, role):
    """The policy engine with its policies, enforced on the Gateway."""
    existing = find_engines()
    engine_id = (
        existing[0]["policyEngineId"]
        if existing
        else control.create_policy_engine(
            name=ENGINE_NAME,
            description="Rules for the UnderCover gateway",
            tags=PROJECT_TAG,
        )["policyEngineId"]
    )
    engine = wait_for(
        lambda: control.get_policy_engine(policyEngineId=engine_id), "Policy engine"
    )
    engine_arn = engine["policyEngineArn"]
    allow(
        GATEWAY_ROLE_NAME,
        "undercover-gateway-policy-engine",
        {
            "Effect": "Allow",
            "Action": "bedrock-agentcore:GetPolicyEngine",
            "Resource": engine_arn,
        },
        {
            "Effect": "Allow",
            "Action": [
                "bedrock-agentcore:AuthorizeAction",
                "bedrock-agentcore:PartiallyAuthorizeActions",
            ],
            "Resource": [engine_arn, gateway["gatewayArn"]],
        },
    )

    # The policies go in first, so the Gateway never enforces an engine with none
    existing = {p["name"]: p["policyId"] for p in find_policies(engine_id)}
    for name, statement in cedar_policies(gateway["gatewayArn"]).items():
        put_policy(engine_id, name, statement, existing.get(name))

    for _ in range(20):
        try:
            control.update_gateway(
                gatewayIdentifier=gateway["gatewayId"],
                policyEngineConfiguration={"arn": engine_arn, "mode": "ENFORCE"},
                **gateway_settings(role),
            )
            break
        except control.exceptions.ValidationException as error:
            if "GetPolicyEngine" not in str(error):
                raise
            print("Waiting for the role's new permission to reach AgentCore")
            time.sleep(5)
    else:
        raise RuntimeError("The Gateway could not use the policy engine")
    wait_for(
        lambda: control.get_gateway(gatewayIdentifier=gateway["gatewayId"]), "Gateway"
    )


def deploy_gateway(app_url, context_url, api_key):
    provider = put_key_provider(api_key)
    role = make_gateway_role(provider)
    gateway = make_gateway(role)
    put_targets(gateway["gatewayId"], app_url, context_url, provider, api_key)
    enforce_policy(gateway, role)
    return gateway["gatewayUrl"]


# The two Memories


def find_memories(name):
    """Memory ids are the name, a hyphen and a suffix."""
    found = pages(control, "list_memories", "memories")
    return [
        m["id"]
        for m in found
        if m["id"].startswith(f"{name}-") and m["status"] != "DELETING"
    ]


def make_memory(name, description, strategies):
    """A Memory, made the first time. A new one takes a few minutes."""
    existing = find_memories(name)
    memory_id = (
        existing[0]
        if existing
        else control.create_memory(
            name=name,
            description=description,
            eventExpiryDuration=7,
            memoryStrategies=strategies,
            tags=PROJECT_TAG,
        )["memory"]["id"]
    )
    wait_for(lambda: control.get_memory(memoryId=memory_id)["memory"], f"Memory {name}")
    return memory_id


def strategy(kind, name, namespace):
    return {kind: {"name": name, "namespaceTemplates": [namespace]}}


def deploy_memories():
    agent = make_memory(
        AGENT_MEMORY,
        "The UnderCover Agent's memory of each customer",
        [
            strategy(
                "semanticMemoryStrategy",
                "customer_facts",
                "/customers/{actorId}/facts/",
            ),
            strategy(
                "summaryMemoryStrategy",
                "claim_summaries",
                "/customers/{actorId}/claims/{sessionId}/",
            ),
        ],
    )
    copilot = make_memory(
        COPILOT_MEMORY,
        "The UnderCover Copilot's memory of each handler",
        [
            strategy(
                "userPreferenceMemoryStrategy",
                "handler_preferences",
                "/handlers/{actorId}/preferences/",
            ),
            strategy(
                "semanticMemoryStrategy", "handler_facts", "/handlers/{actorId}/facts/"
            ),
        ],
    )
    return agent, copilot


# The two runtimes, through the AgentCore CLI


def find_runtime(name):
    found = pages(control, "list_agent_runtimes", "agentRuntimes")
    matching = [r["agentRuntimeArn"] for r in found if r["agentRuntimeName"] == name]
    if not matching:
        raise RuntimeError(f"No runtime named {name}. Did agentcore deploy succeed?")
    return matching[0]


def unset_settings(names):
    """Take settings out of agentcore/.env.local, if they are there."""
    present = dotenv_values(LOCAL_ENV) if LOCAL_ENV.exists() else {}
    for name in names:
        if name in present:
            unset_key(LOCAL_ENV, name)


def deploy_runtimes(secrets, settings):
    """Write the runtimes' secrets and settings to agentcore/.env.local, which git
    ignores, and deploy. The CLI puts the secrets in AgentCore Identity."""
    LOCAL_ENV.touch(mode=0o600)
    LOCAL_ENV.chmod(0o600)
    unset_settings(name for name in SETTINGS if name not in settings)
    for name, value in secrets.items():
        set_key(LOCAL_ENV, f"AGENTCORE_CREDENTIAL_{name}", value)
    for name, value in settings.items():
        set_key(LOCAL_ENV, name, value)
    if not (REPO / "agentcore" / "cdk" / "node_modules").exists():
        run("npm", "ci", "--prefix", "agentcore/cdk")
    run("agentcore", "deploy")
    return find_runtime(AGENT_RUNTIME), find_runtime(COPILOT_RUNTIME)


def check_health(app_url, runtime_arns):
    response = requests.get(f"{app_url}/api/health", timeout=60)
    response.raise_for_status()
    print(f"App: {response.json()}")
    for arn in runtime_arns:
        reply = data_plane.invoke_agent_runtime(
            agentRuntimeArn=arn,
            runtimeSessionId=f"deploy-{uuid.uuid4()}",
            payload=json.dumps({"operation": "health"}),
        )
        print(f"{arn.rsplit('/', 1)[-1]}: {json.loads(reply['response'].read())}")


def runtime_log_groups():
    return [
        g["logGroupName"]
        for g in pages(
            logs, "describe_log_groups", "logGroups", logGroupNamePrefix=RUNTIME_LOGS
        )
    ]


# The commands


def check_ready():
    """Stop before anything is created if something is missing."""
    missing = [name for name in REQUIRED if not os.getenv(name)]
    if missing:
        sys.exit(f"Missing from .env: {', '.join(missing)}")
    if ":5432/" not in os.environ["DATABASE_URL"]:
        sys.exit("DATABASE_URL must be Supabase's session pooler, on port 5432")
    for tool in ["uv", "npm", "agentcore"]:
        if not shutil.which(tool):
            sys.exit(f"{tool} is not installed")
    if not json.loads(AGENTCORE_JSON.read_text())["runtimes"]:
        sys.exit("agentcore/agentcore.json declares no runtimes. Restore it first")


def up(arguments):
    check_ready()
    if not os.getenv("MODEL_NAME"):
        print("MODEL_NAME isn't set, so the agents will use a paid model.")
    if arguments.seed:
        print("--seed DELETES every record in the database and seeds it again.")
    if not arguments.yes and input("Deploy? Type yes: ") != "yes":
        sys.exit("Nothing was changed")

    api_key = os.environ["UNDERCOVER_API_KEY"]
    # Lambda and Runtime start many short copies, so they use the transaction pooler
    database_url = os.environ["DATABASE_URL"].replace(":5432/", ":6543/")
    models = {name: os.environ[name] for name in OPTIONAL if os.getenv(name)}
    app_environment = {
        "DATABASE_URL": database_url,
        "VITE_SUPABASE_URL": os.environ["VITE_SUPABASE_URL"],
        "UNDERCOVER_API_KEY": api_key,
        **models,
    }

    # The app doesn't prepare the database on Lambda. This makes missing tables, and
    # loads the sample data only if there are no claims
    run("uv", "run", "python", "-c", "from backend.db import engine; engine()")
    app_url = deploy_app(app_environment)
    context_url = deploy_context()
    gateway_url = deploy_gateway(app_url, context_url, api_key)
    agent_memory, copilot_memory = deploy_memories()
    agent_arn, copilot_arn = deploy_runtimes(
        {
            "OPENROUTER_API_KEY": os.environ["OPENROUTER_API_KEY"],
            "UNDERCOVER_API_KEY": api_key,
            "DATABASE_URL": database_url,
        },
        {
            "UNDERCOVER_API": app_url,
            "UNDERCOVER_GATEWAY_URL": gateway_url,
            "UNDERCOVER_MEMORY_ID": agent_memory,
            "UNDERCOVER_COPILOT_MEMORY_ID": copilot_memory,
            **models,
        },
    )

    # Point the app at the runtimes
    allow(
        APP_ROLE_NAME,
        "undercover-app-runtime",
        {
            "Effect": "Allow",
            "Action": "bedrock-agentcore:InvokeAgentRuntime",
            "Resource": [
                r
                for arn in (agent_arn, copilot_arn)
                for r in (arn, f"{arn}/runtime-endpoint/*")
            ],
        },
    )
    lambda_client.update_function_configuration(
        FunctionName=APP_FUNCTION,
        Environment={
            "Variables": app_environment
            | dict(zip(RUNTIME_SETTINGS, (agent_arn, copilot_arn), strict=True))
        },
    )
    lambda_client.get_waiter("function_updated_v2").wait(FunctionName=APP_FUNCTION)

    if arguments.seed:
        run("npm", "run", "seed")
    check_health(app_url, [agent_arn, copilot_arn])
    for group in runtime_log_groups():
        logs.put_retention_policy(logGroupName=group, retentionInDays=LOG_DAYS)
    print(f"\nDeployed: {app_url}")


def find_stacks():
    return pages(cloudformation, "describe_stacks", "Stacks")


def find_functions():
    names = [
        f["FunctionName"] for f in pages(lambda_client, "list_functions", "Functions")
    ]
    return [n for n in names if n in (APP_FUNCTION, CONTEXT_FUNCTION)]


def find_roles():
    names = [r["RoleName"] for r in pages(iam, "list_roles", "Roles")]
    return [
        n for n in names if n in (APP_ROLE_NAME, CONTEXT_ROLE_NAME, GATEWAY_ROLE_NAME)
    ]


def status(_arguments):
    found = {
        "Lambda functions": find_functions(),
        "Gateways": [g["name"] for g in find_gateways()],
        "Policy engines": [e["name"] for e in find_engines()],
        "API key providers": find_key_providers(),
        "Memories": find_memories(AGENT_MEMORY) + find_memories(COPILOT_MEMORY),
        "Runtimes": [
            r["agentRuntimeName"]
            for r in pages(control, "list_agent_runtimes", "agentRuntimes")
            if r["agentRuntimeName"].startswith("undercover_")
        ],
        "Stacks": [
            s["StackName"]
            for s in find_stacks()
            if s["StackName"] in (STACK_NAME, "CDKToolkit")
        ],
        "IAM roles": find_roles(),
        "Runtime log groups": runtime_log_groups(),
    }
    for label, names in found.items():
        print(f"{label + ':':<20}{', '.join(names) or 'none'}")


def remove_runtimes():
    """Delete the stack with both runtimes. `agentcore remove all` empties
    agentcore.json, so keep its text and write it back, whatever happens."""
    if STACK_NAME not in [s["StackName"] for s in find_stacks()]:
        return
    configuration = AGENTCORE_JSON.read_text()
    try:
        run("agentcore", "remove", "all", "--yes")
        run("agentcore", "deploy", "--yes")
    finally:
        AGENTCORE_JSON.write_text(configuration)


def delete_gateway():
    for gateway in find_gateways():
        gateway_id = gateway["gatewayId"]
        for target in find_targets(gateway_id):
            control.delete_gateway_target(
                gatewayIdentifier=gateway_id, targetId=target["targetId"]
            )
        wait_until_gone(
            lambda gateway_id=gateway_id: find_targets(gateway_id), "Targets"
        )
        control.delete_gateway(gatewayIdentifier=gateway_id)
        print("Deleted the Gateway")
    # AWS won't delete a policy engine while a Gateway still uses it
    wait_until_gone(find_gateways, "Gateway")
    for engine in find_engines():
        engine_id = engine["policyEngineId"]
        for policy in find_policies(engine_id):
            control.delete_policy(policyEngineId=engine_id, policyId=policy["policyId"])
        wait_until_gone(
            lambda engine_id=engine_id: find_policies(engine_id), "Policies"
        )
        control.delete_policy_engine(policyEngineId=engine_id)
        print("Deleted the policy engine")
    for name in find_key_providers():
        control.delete_api_key_credential_provider(name=name)
        print(f"Deleted credential provider {name}")


def delete_bootstrap():
    """Delete the CDK bootstrap, unless a stack of another project still needs it."""
    stacks = find_stacks()
    if "CDKToolkit" not in [s["StackName"] for s in stacks]:
        return
    users = [
        s["StackName"]
        for s in stacks
        if "cdk-hnb659fds-cfn-exec-role" in s.get("RoleARN", "")
        and s["StackName"] != "CDKToolkit"
    ]
    if users:
        print(f"Keeping the CDK bootstrap, which these stacks need: {', '.join(users)}")
        return
    s3 = session.resource("s3")
    bucket = s3.Bucket(f"cdk-hnb659fds-assets-{account}-{region}")  # pyright: ignore[reportAttributeAccessIssue]
    if bucket.creation_date:
        bucket.object_versions.delete()
    cloudformation.delete_stack(StackName="CDKToolkit")
    cloudformation.get_waiter("stack_delete_complete").wait(StackName="CDKToolkit")
    if bucket.creation_date:
        bucket.object_versions.delete()
        bucket.delete()
    print("Deleted the CDK bootstrap")


def delete_token_vault_key():
    """Delete the KMS key the AgentCore CLI may have made for the token vault."""
    config = control.get_token_vault(tokenVaultId="default").get("kmsConfiguration", {})
    if config.get("keyType") != "CustomerManagedKey":
        return
    key = config["kmsKeyArn"]
    description = kms.describe_key(KeyId=key)["KeyMetadata"].get("Description", "")
    if not description.startswith("AgentCore Identity encryption key"):
        print(f"Keeping the token vault's key, which the CLI didn't make: {key}")
        return
    control.set_token_vault_cmk(
        tokenVaultId="default", kmsConfiguration={"keyType": "ServiceManagedKey"}
    )
    kms.schedule_key_deletion(KeyId=key, PendingWindowInDays=7)
    print("The token vault's key will be deleted in 7 days")


def down(arguments):
    print(
        "This deletes UnderCover from this AWS account and Region, for good, with what"
    )
    print("both Memories learned. The Supabase database isn't touched.")
    if input("Type undercover to go on: ") != "undercover":
        sys.exit("Nothing was deleted")

    remove_runtimes()
    unset_settings(SETTINGS)
    delete_gateway()
    for memory_id in find_memories(AGENT_MEMORY) + find_memories(COPILOT_MEMORY):
        control.delete_memory(memoryId=memory_id)
        print(f"Deleted memory {memory_id}")
    for name in find_functions():
        lambda_client.delete_function(FunctionName=name)
        print(f"Deleted function {name}")
    for name in find_roles():
        for policy in iam.list_role_policies(RoleName=name)["PolicyNames"]:
            iam.delete_role_policy(RoleName=name, PolicyName=policy)
        iam.delete_role(RoleName=name)
        print(f"Deleted role {name}")
    function_logs = [f"/aws/lambda/{n}" for n in (APP_FUNCTION, CONTEXT_FUNCTION)]
    for name in function_logs + runtime_log_groups():
        with contextlib.suppress(logs.exceptions.ResourceNotFoundException):
            logs.delete_log_group(logGroupName=name)
    if arguments.bootstrap:
        delete_bootstrap()
    delete_token_vault_key()
    status(arguments)


def main():
    global account  # noqa: PLW0603
    parser = argparse.ArgumentParser(
        description="Deploy UnderCover to AWS, or remove it."
    )
    commands = parser.add_subparsers(required=True)
    deploy = commands.add_parser("up", help="create or update everything")
    deploy.add_argument(
        "--seed", action="store_true", help="wipe the database and seed it again"
    )
    deploy.add_argument("--yes", action="store_true", help="don't ask before deploying")
    deploy.set_defaults(command=up)
    commands.add_parser("status", help="list what's on AWS").set_defaults(
        command=status
    )
    remove = commands.add_parser("down", help="delete everything")
    remove.add_argument(
        "--bootstrap", action="store_true", help="delete the CDK bootstrap too"
    )
    remove.set_defaults(command=down)
    arguments = parser.parse_args()

    if not region:
        sys.exit("No AWS Region is configured")
    account = session.client("sts").get_caller_identity()["Account"]
    print(f"AWS account {account}, Region {region}")
    arguments.command(arguments)


if __name__ == "__main__":
    main()
