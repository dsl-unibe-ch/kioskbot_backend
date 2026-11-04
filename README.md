## Prerequisite
<details>
<summary>Click to expand</summary>

- Docker

- Install Python 3.14.7

- To assess the performance of the RAG Agent, create an account on [Langfuse](https://cloud.langfuse.com/), create a project and generate a new key

</details>

## Configure the Python environment
<details>
<summary>Click to expand</summary>

- Install `uv`: 

```bash
pip install uv==0.8.14
```

- Create virtual environment: 
```bash
uv venv .venv --python 3.14.7
```

- Activate with: 
```bash
source .venv/bin/activate
```

- Install the libraries (including dev): 
```bash
uv pip install -r pyproject.toml --extra dev
```

- Install pre-commit: 
```bash
pre-commit install
```

</details>

## Configure the environment variables
<details>
<summary>Click to expand</summary>

1. Copy `.env.dev.example` to `.env.dev` and `.env.prod.example` to `.env.prod`.
2. Populate only the non-Azure entries (Langfuse keys, frontend URLs, feature toggles, etc.). Keep all `AZURE_*` values exactly as provided in the example files.
3. Later, when you run through the Terraform steps, `make write-output-to-env-{ENV}` rewrites the `AZURE_*` placeholders with the outputs from Terraform, so there’s no need to touch them now.
4. Each time you regenerate `.env.{ENV}` with that command, double-check your non-Azure secrets (e.g., Langfuse keys) because the script resets those fields to the defaults from `.env.{ENV}.example`; you remain responsible for reapplying the real values.

### Agentic search settings

The chatbot supports two retrieval modes, switched by `ENABLE_AGENTIC_SEARCH`:

| Variable | Default | Description |
|----------|---------|-------------|
| `ENABLE_AGENTIC_SEARCH` | `True` | `True` - multi-step agentic RAG (agent rewrites queries, retrieves iteratively, decides when to stop). `False` - single-pass RAG (one translate, embed, retrieve, answer cycle). |
| `AGENTIC_MAX_NUM_RETRIEVALS` | `3` | Maximum Azure AI Search calls per query. |
| `AGENTIC_MAX_NUM_ACTIONS` | `12` | Maximum total tool invocations per agent loop (retrieval + rewrite + stop checks). |
| `AGENTIC_MAX_LATENCY` | `8` | Soft latency budget in seconds (informational). |
| `AGENTIC_MAX_TOKEN_BUDGET` | `10000` | Token budget for the agent loop. |
| `AGENTIC_RECURSION_LIMIT` | `25` | LangGraph recursion limit for the agent graph. |

### Redis session settings

Chat history is persisted in Redis so sessions survive across multiple API pods. Redis runs as an in-cluster service deployed by Helm - no separate Terraform provisioning is needed.

The session is identified by a **`session_id` HTTP cookie** set by `GET /initialize-agent`. The browser and Locust's `HttpUser` send the cookie automatically on every subsequent request, so no `session_id` field is needed in request bodies.

Cookie behaviour is controlled by two explicit `.env.*` variables, not hardcoded per environment:

| Variable | dev (local↔local) | dev (local FE → cloud BE) | prod |
|---|---|---|---|
| `COOKIE_SECURE` | `false` | `true` | `true` |
| `COOKIE_SAMESITE` | `lax` | `none` | `none` |

> `SameSite=None` requires `Secure=True` (browsers reject the cookie otherwise). Use `none`+`true` whenever the frontend and backend are on different origins.

| Variable | Default | Description |
|----------|---------|-------------|
| `REDIS_HOST` | `redis` | Redis hostname - use `redis` for both Docker Compose and Kubernetes (matches the service name). |
| `REDIS_PORT` | `6379` | Redis port. |
| `REDIS_PASSWORD` | *(empty)* | Redis password. Leave empty for local dev; set for prod. |
| `REDIS_SESSION_TTL_SECONDS` | `3600` | How long a session (and its cookie) is kept after the last request (seconds). |

</details>


## ETL pipeline for Azure Search
<details>
<summary>Click to expand</summary>

- The ETL pipeline which takes care of crawling and indexing has been moved to a new repository called the [kioskbot_etl](https://github.com/dsl-unibe-ch/kioskbot_etl).

- To ensure that the index is correctly created, the logs must be checked according to the process described in [create-update-crawl-jobs](https://github.com/dsl-unibe-ch/kioskbot_etl/blob/main/README.MD#create-update-crawl-jobs) section of the [kioskbot_etl](https://github.com/dsl-unibe-ch/kioskbot_etl) repository.

- Naming Convention of the Indexes: An index is named after the customer such as `kb-{CUSTOMER_NAME}`. For example, `kb-quality`or `kb-innovation`. 

The list of customers can be found in `app/agent/utils.py` under the `customer_name_root_url_mapping` dict.

</details>

## Generate assessment dataset for the RAG Agent
<details>
<summary>Click to expand</summary>

In the file: `download_processed_data.py` a selected workbook from Azure Blob Storage is fetched. Since the latest timestamped ETL folder may still be incomplete, first check the Azure Portal and identify a complete ETL run. The selected blob path should have the format: `<environment>/<customer_name>/<run_timestamp>/processed_data.xlsx`

### To download the selected ETL workbook, run:
```bash
make download-processed-data BLOB_PATH=<environment>/<customer_name>/<run_timestamp>/processed_data.xlsx
# example
make download-processed-data BLOB_PATH=dev/quality/1773869498/processed_data.xlsx
```

 It then uses `generate_assessment_dataset.py` to generate answerable question–answer pairs with supporting sentences, save them locally as JSONL, and uploads them as a dataset to Langfuse. This dataset is used by `test_rag_agent_answerable_questions.py` to evaluate RAG agent correctness.

 ### Optional: prompt review 

Different prompts for generating answerable Q&A pairs can be tested locally before uploading a final dataset to Langfuse. The prompt used for testing is stored here:

`tests/data/prompt_review/answerable_questions_prompt.txt`

To test a new prompt, edit this file and add the prompt you want to try. Then run:

```bash
make generate-prompt-review-dataset SOURCE_PATH=tests/data/<environment>/<customer_name>/<run_timestamp>/processed_data.xlsx
# example
make generate-prompt-review-dataset SOURCE_PATH=tests/data/dev/quality/1773869498/processed_data.xlsx

```
Each run creates a new folder under: `tests/data/prompt_review/run_XXX/`


After selecting the best prompt, set the best prompt path in:

`scripts/assessment_data/generate_assessment_dataset.py`
for example:

`PROMPT_PATH = Path("tests/data/prompt_review/run_003/prompt.txt")`


### To generate the assessment dataset, run

```bash
make generate-assessment-dataset SOURCE_PATH=tests/data/<environment>/<customer_name>/<run_timestamp>/processed_data.xlsx
# example
make generate-assessment-dataset SOURCE_PATH=tests/data/dev/quality/1773869498/processed_data.xlsx
```

### What it produces

- **Local JSONL**: `tests/data/<CUSTOMER_NAME>/generated_answerable_questions.jsonl`  
  Each line is a JSON object with `question`, `groundtruth_answer`, and `supporting_sentences`.

- **Langfuse dataset**: `<CUSTOMER_NAME>_answerable_questions`  
  Each item has `input: {question}`, `expected_output: {groundtruth_answer}`, and `metadata: {supporting_sentences, customer_name}`.

If the combined text exceeds the model's context window it is automatically split into chunks and questions are generated per chunk.

</details>

## Download production user logs

<details>
<summary>Click to expand</summary>

Downloads chatbot interaction logs from Azure Blob Storage (production by default), filters to production payloads, and splits the results into one Excel file per customer under `tests/data/downloaded_prod_logs/`.

These Excel files are the input for `generate-chatbot-regression-cases`.

### Run

```bash
make download-user-logs
# or explicitly for a specific environment:
ENV=prod make download-user-logs
```

### What it produces

- `tests/data/downloaded_prod_logs/<CUSTOMER_NAME>.xlsx` — one file per customer, containing the raw chatbot interaction records from prod.

### Prerequisites

- `AZURE_STORAGE_ACCOUNT_PRIMARY_CONNECTION_STRING` and `AZURE_CONTAINER_STORAGE_NAME` must be set in `.env.prod` (populated automatically by `make write-output-to-env-prod`).

</details>

## Generate chatbot regression cases

<details>
<summary>Click to expand</summary>

Reads the downloaded prod-log Excel for a given customer, uses an LLM to label each interaction (scope, language, retrieval), saves the cases locally as JSONL, and uploads them to a Langfuse dataset.

These cases are used by `test_rag_routing_regression.py` to run behavioural regression tests.

### Prerequisites

Run `make download-user-logs` first so the input Excel files exist.

### Run

```bash
make generate-chatbot-regression-cases CUSTOMER_NAME=quality
# or
make generate-chatbot-regression-cases CUSTOMER_NAME=innovation
```

### What it produces

- **Local JSONL**: `tests/data/<CUSTOMER_NAME>/regression_cases.jsonl`
- **Langfuse dataset**: `<CUSTOMER_NAME>_regression_cases`  
  Each item has `input: {message, history}`, `expected_output: {scope_label, same_language, should_retrieve}`.

</details>

## Terraform
<details>
<summary>Description</summary>

The `terraform` setup is separated on three levels.
1. `global` contains the resources for `container_registry`, `storage_account` and `keyvault` under a global resource group.
2. `dev` and `prod` each have their own resource groups containing respective `openai`, `network_aks` and `search_services` resources.
3. `dev-node` and `prod-node` each have a kubernetes cluster intended for usage in `dev` and `prod` environments respectively.

The reason for this three-level separation is to have some common resources shared between `dev` and `prod` environments under `global` which cannot be destroyed. The `global` resources should be created before `dev` and `prod`.
</details>
<details>
<summary>Setup</summary>

- Install Terraform
  - Windows: Run from Powershell as admin
    ```bash
    choco install terraform
    choco install azure-cli
    Invoke-WebRequest -Uri https://aka.ms/installazurecliwindows -OutFile .\AzureCLI.msi; Start-Process msiexec.exe -Wait -ArgumentList '/I AzureCLI.msi /quiet'; rm .\AzureCLI.msi
    ```
  - Mac:
    ```bash
    brew install tfenv
    tfenv install 1.13.3
    tfenv use 1.13.3
    terraform version
    ```
- Under the folder `scripts/terraform/azure/environments/`, create `dev.tfvars`, `prod.tfvars` and `global.tfvars` using the templates `dev.tfvars.example`, `prod.tfvars.example` and `global.tfvars.example` respectively.
- Create a new ssh key for the Kubernetes VM
  ```bash
  ssh-keygen -t rsa -b 2048 -f ~/.ssh/id_rsa_aks -C "Your_Email_Address"
  ```
- Copy the public ssh key with `cat ~/.ssh/id_rsa_aks.pub` and assign it to `aks_admin_ssh_public_keys` in `scripts/terraform/azure/environments/dev.tfvars` and `scripts/terraform/azure/environments/prod.tfvars`.
- Login: Select the subscription id.
  ```bash
  make az-login
  ```
- Set subscription: The subscription selected while login in is set again explicitly.
  ```bash
  make az-set-subscription
  ```
- Create `.env.dev` and/or `.env.prod` files with the environment variables (see section [Configure the environment variables](#configure-the-environment-variables))
- Replace `"your-azure-subscription_id"` in `{ENV}.tfvars` with the actual subscription ID you are using—this should match the subscription that the command `make az-set-subscription` returned. This ensures Terraform uses the correct Azure subscription for resource creation.
- API access is routed through APIM; only requests coming from APIM's public outbound IP addresses are allowed to reach the AKS, and requests coming from other IPs get blocked by the NSG. You can optionally use `aks_api_destination_port` to restrict which port(s) are open: `"*"` opens all ports (default), a specific port like `"8000"`, or a port range like `"30000-32767"`.
- Initialise terraform
  ```bash
  make terraform-init
  ```
- Validate terraform
  ```bash
  make terraform-validate
  ```
</details>

<details>
<summary>Provisioning the `global` environment</summary>

- Provisioning the `global` environment (should precede `dev` and `prod` provisioning)
  - Create or select workspace (if already created)
    ```bash
    make terraform-workspace-global
    ```
  - Create a plan (plans are output and stored as `scripts/terraform/azure/global.plan`)
    ```bash
    make terraform-plan-global
    ```
  - Apply the plan created above
    ```bash
    make terraform-apply-global
    ```
  - Extract Output (The output is used to populate the `dev|prod` .env files)
    ```bash
    make terraform-output-global
    ```
  - Save secrets on Storage container account [Optional]
    ```bash
    make write-secrets-to-container-global
    ```
  - Destroy resources
    - For `global` environment destroying is not possible by design. Therefore, following command will echo an error.
      ```bash
      make terraform-destroy-global
      ```
</details>

<details>
<summary>Provisioning the `dev` environment</summary>

 - Provisioning the `dev` environment
   - Go to Azure portal -> PIM -> Groups -> Activate `PIM_Azure_mg-dsl-informationskiosk-owner`
   - Run `az logout` and `make az-login` to refresh credentials
   - Create or select workspace (if already created)
        ```bash
        make terraform-workspace-dev
        ```
   - <a id="terraform-plan-dev"></a> **Create a plan.** Plans are output and stored as `scripts/terraform/azure/dev.plan`.
        ```bash
        make terraform-plan-dev
        ```
   - <a id="terraform-apply-dev"></a> **Apply the plan** created above (dev)
        ```bash
        make terraform-apply-dev
        ```
        **Note** that the execution of the apply command might take approximately 1 hour, as the Azure API Management process requires some time to be created.
   - **Configure Kubernetes Dashboard** by following [Kubernetes Dashboard](#kubernetes-dashboard)
   - <a id="terraform-output-dev"></a> **Extract Output (dev)**
    The output is used to populate the `.env.dev` file.
        ```bash
        make terraform-output-dev
        ```
   - <a id="write-output-to-env-dev"></a> **Update the `.env.dev` file (dev)**
        ```bash
        make write-output-to-env-dev
        ```
   - In `.env.dev`, populate only the non-Azure entries (Langfuse keys, frontend URLs, feature toggles, etc.)
   - <a id="write-secrets-to-container-dev"></a> **Save secrets** on Storage container account [Optional] (dev)
        ```bash
        make write-secrets-to-container-dev
        ```
   - Follow the Deployment process as described in [Helm](#helm)
      ### First Time Only Deployment Dev
      If you are deploying for the first time with Helm, the Helm chart creates the API service as LoadBalancer. Azure then assigns an `EXTERNAL_IP` to the service `kioskbot-backend-{ENV}-api`. This LoadBalancer `EXTERNAL_IP` is extracted with `make get-aks-external-ip` to be used by the API Management resource to generate the `APIM_URL`. The `APIM_URL` is then saved as the `BACKEND_URL`. To finish the setting up of the API Management resource, the following steps need to be completed.
      - Update the APIM backend URL: 
      **NOTE** The name of the `apim_name` defined in `{ENV}.tfvars` **must** be unique in Azure, otherwise the deployment will fail.
          ```bash
          make update-apim-backend-url ENV=dev
          ```          
      - Run the commands for [plan](#terraform-plan-dev), [apply](#terraform-apply-dev) and [output](#terraform-output-dev) respectively and wait for one minute for the deployment to finish.
      - Run the command for [writing the output to the env file](#write-output-to-env-dev). This will copy the `APIM_URL` into the `BACKEND_URL` in the `.env.{ENV}` file. The updated  `BACKEND_URL` can then be used inside the app and for any `e2e` tests. 
      - Run the command for [writing the secrets to the container](#write-secrets-to-container-dev).
      - Ensure that the index is correctly populated by using the steps mentioned in [ETL](#etl-pipeline-for-azure-search). 
   - **Destroy resources**: Some resources such as OpenAI and APIM are soft deleted due to UniBE Policies. As part of the destroy processess, we purge these resources. The destroy command uses the `PURGE_LOCATION=SwitzerlandNorth` by default. If the resources are in a different location, the `PURGE_LOCATION` needs to be set explicitly.
        ```bash
        make terraform-destroy-dev
        ```
      **Note** that the execution of the destroy command might take approximately 1 hour, as the Azure API Management process requires some time to be destroyed.
</details>


<details>
<summary>Provisioning the `prod` environment</summary>

 - Provisioning the `prod` environment
   - Go to Azure portal -> PIM -> Groups -> Activate `PIM_Azure_mg-dsl-informationskiosk-owner`
   - Run `az logout` and `make az-login` to refresh credentials
   - Create or select workspace (if already created)
        ```bash
        make terraform-workspace-prod
        ```
   - <a id="terraform-plan-prod"></a> **Create a plan.** Plans are output and stored as `scripts/terraform/azure/prod.plan`.
        ```bash
        make terraform-plan-prod
        ```
   - <a id="terraform-apply-prod"></a> **Apply the plan** created above (prod)
        ```bash
        make terraform-apply-prod
        ```
        **Note** that the execution of the apply command might take approximately 1 hour, as the Azure API Management process requires some time to be created.
   - **Configure Kubernetes Dashboard** by following [Kubernetes Dashboard](#kubernetes-dashboard)
   - <a id="terraform-output-prod"></a> **Extract Output (prod)**
    The output is used to populate the `.env.prod` file.
        ```bash
        make terraform-output-prod
        ```
   - <a id="write-output-to-env-prod"></a> **Update the `.env.prod` file (prod)**
        ```bash
        make write-output-to-env-prod
        ```
   - In `.env.prod`, populate only the non-Azure entries (Langfuse keys, frontend URLs, feature toggles, etc.)
   - <a id="write-secrets-to-container-prod"></a> **Save secrets** on Storage container account [Optional] (prod)
        ```bash
        make write-secrets-to-container-prod
        ```
   - Follow the Deployment process as described in [Helm](#helm)
      ### First Time Only Deployment Prod
      If you are deploying for the first time with Helm, the Helm chart creates the API service as LoadBalancer. Azure then assigns an `EXTERNAL_IP` to the service `kioskbot-backend-{ENV}-api`. This LoadBalancer `EXTERNAL_IP` is extracted with `make get-aks-external-ip` to be used by the API Management resource to generate the `APIM_URL`. The `APIM_URL` is then saved as the `BACKEND_URL`. To finish the setting up of the API Management resource, the following steps need to be completed.
      - Update the APIM backend URL: 
      **NOTE** The name of the `apim_name` defined in `{ENV}.tfvars` **must** be unique in Azure, otherwise the deployment will fail.
          ```bash
          make update-apim-backend-url ENV=prod
          ```
          
      - Run the commands for [plan](#terraform-plan-prod), [apply](#terraform-apply-prod) and [output](#terraform-output-prod) respectively and wait for one minute for the deployment to finish.
      - Run the command for [writing the output to the env file](#write-output-to-env-prod). This will copy the `APIM_URL` into the `BACKEND_URL` in the `.env.{ENV}` file. The updated  `BACKEND_URL` can then be used inside the app and for any `e2e` tests. 
      - Run the command for [writing the secrets to the container](#write-secrets-to-container-prod).
      - The search index needs to be populated and to do so follow the instructions explained in [ETL](#etl-pipeline-for-azure-search).
   - **Destroy resources**: Some resources such as OpenAI and APIM are soft deleted due to UniBE Policies. As part of the destroy processess, we purge these resources. The destroy command uses the `PURGE_LOCATION=SwitzerlandNorth` by default. If the resources are in a different location, the `PURGE_LOCATION` needs to be set explicitly.
        
        ```bash
        make terraform-destroy-prod
        ```
      **Note** that the execution of the destroy command might take approximately 1 hour, as the Azure API Management process requires some time to be destroyed.
</details>

<details>
<summary>Additional utility commands (optional)</summary>

 - Rewrite Terraform configuration files to a canonical format and style.
    ```bash
    make terraform-fmt
    ```
 - Output the value of a single variable, For example:
    ```bash
    make terraform-output-var VAR=AZURE_OPENAI_ENDPOINT
    ```
</details>

## Kubernetes Dashboard
<details>
<summary>Click to expand</summary>

- Prerequisites:
     - Install Helm
        - Windows : Run from Powershell as admin
            ```bash
            choco install kubernetes-helm
            ```
        - Mac : 
            ```
            brew install helm
            ```
            - Login: Select the subscription id.
    ```bash 
    make az-login
    ```

- Set subscription: The subscription selected while login in is set again explicitly.
    ```bash
    make az-set-subscription
    ```

- Configure the local kubectl to connect to the AKS cluster:
    ```bash
    make get-aks-credentials
    ```

- Install the dashboard:
    ```bash
    make helm-dashboard-install
    ```

- Port-forward to access the dashboard locally:
    ```bash
    make helm-dashboard-port
    ```
    - Open https://localhost:8443 in the browser

- Login to the dashboard:

    - Create a ServiceAccount named `dashboard-admin` in the `kubernetes-dashboard` namespace and give it cluster-admin privileges:
    ```bash
    make create-dashboard-admin-service-account-and-cluster-role-binding
    ```
    - Generate a token:
    ```bash
    kubectl -n kubernetes-dashboard create token dashboard-admin
    ```
    - Copy and paste the token into the dashboard login page https://localhost:8443

- Check the status of the dashboard:
    ```bash
    make helm-dashboard-status
    ```

- Uninstall the dashboard:
    ```bash
    make helm-dashboard-uninstall
    ```

</details>

## Infrastructure and Deployment

<details>

### Resource groups
- Dev: `rg-kb-dev-001` (see `scripts/terraform/azure/environments/dev.tfvars`)
- Prod: `rg-kb-prod-001` (see `scripts/terraform/azure/environments/prod.tfvars`)
- Global: `rg-kb-global-001` (see `scripts/terraform/azure/environments/global.tfvars`)

### Naming convention
- Pattern: `<abbr>-kb-<env>-<nnn>` where:
  - `<abbr>`: service abbreviation (e.g., `rg` resource group, `kv` key vault, `ss` search service, `ao` Azure OpenAI, `sa` storage account, `acr` container registry)
  - `<env>`: `dev` or `prod`
  - `<nnn>`: incremental numeric suffix, zero-padded (e.g., `001`)

Examples
- Resource group: `rg-kb-dev-001`
- Key Vault: `kv-kb-dev-001`
- Search Service: `ss-kb-dev-001`
- Storage Account: `kioskbotsadev001` (global uniqueness constraints apply; uses `sa` plus env and suffix)
- Container Registry: `kioskbotcrdev001` (global uniqueness constraints apply)

### Tags
Common tags are applied via a shared local map and passed to modules:
- In `{ENV}.tfvars`, set `environment = "dev|prod"` and optionally `owner`.
- These are injected into resources by Terraform automatically through module inputs.
- If you need resource-specific extra tags, you can still set resource-level tags in the module; they will override common tags on key conflicts.

</details>


## Helm
<details>
<summary>Click to expand</summary>

This Helm chart deploys the KioskBot backend application to Kubernetes, including Kafka, the API service, the Kafka consumer, and Redis (session store). Here's the flow:
```
Template Files + Values Files → Helm Renders → Final YAML → Kubernetes API → Running Pods
```

### Prerequisites

- Kubernetes cluster already deployed (see section [Terraform](#terraform))
- `kubectl` installed
    - Windows : Run from Powershell as admin
        ```bash
        choco install kubernetes-cli
        ```
    - Mac :  
        ```bash
        brew install kubectl@1.34.1
        ```
- `helm` CLI installed
    - Windows : Run from Powershell as admin
        ```bash
        choco install kubernetes-helm
        ```
    - Mac :  
        ```bash
        brew install helm@4.0.1
        ```
- Docker images built and pushed to Azure Container Registry (see section [Docker](#docker))

### First Time Setup

1. **Generate kubeconfig** from Terraform:
    ```bash
    # Dev environment
    make kubeconfig-dev

    # Prod environment
    make kubeconfig-prod
    ```
    This creates `scripts/terraform/azure/outputs/{ENV}.kubeconfig`

2. **Create Kubernetes namespaces and secrets**

    Before deploying, create Kubernetes namespaces and secrets from the environment file:

    ```bash
    # Dev environment
    make k8s-create-namespace-dev
    make k8s-create-secrets-dev

    # Prod environment
    make k8s-create-namespace-prod
    make k8s-create-secrets-prod
    ```

3. **Deploy with Helm**

    Deploy the app on the cluster:
    ```bash
    # Dev environment
    make helm-install-dev

    # Prod environment
    make helm-install-prod
    ```

    > **Note:** After deployment, Kafka may take 2-3 minutes to fully initialize. During this time, API and consumer pods may show `CrashLoopBackOff` or `Error` status while waiting for Kafka to become available. This is expected behavior and the pods will automatically recover once Kafka is ready.

4. **Create API Management Resource**

    After deployment, go to the section [ First Time Only Deployment Dev ](#first_time_only_deployment_dev) or  [ First Time Only Deployment Prod ](#first_time_only_deployment_prod) respectively, to finish provisioning the API Management Resource. 

### Updating the Deployment with a new version of the app

1. **Update the application version in `pyproject.toml`:**
   ```toml
   version = "0.2.0"  # e.g., increment from 0.1.0
   ```

2. **(Optional) Update chart metadata in `helm/Chart.yaml`:**
   - **`appVersion`**: Update to match `pyproject.toml` for documentation purposes (e.g., `"0.2.0"`)
   - **`version`**: Only increment when you modify the Helm chart templates themselves (e.g., adding new deployments, changing resource limits in templates), not for application version updates
   
   Example:
   ```yaml
   apiVersion: v2
   name: kioskbot-backend
   description: A Helm chart for KioskBot Backend Application
   type: application
   version: 0.1.0        # Chart version - increment only for template changes
   appVersion: "0.2.0"   # Application version - sync with pyproject.toml
   ```

3. **Update `.env.{ENV}`** with any new secrets or configuration changes (e.g., `REDIS_PASSWORD`, Langfuse keys).

4. **Build and push the new Docker image:**

   ```bash
   make build-image-{ENV}
   make push-image-{ENV}
   ```

5. **Upgrade the Helm release:**

   ```bash
   make helm-upgrade-{ENV}
   ```

   This also re-syncs the Kubernetes secret from `.env.{ENV}` automatically.

6. **Update APIM backend URL (always required after helm upgrade):**

   Every Helm upgrade may assign a new `EXTERNAL_IP` to the LoadBalancer service. APIM must be updated to point to the new IP, otherwise requests will fail.

   ```bash
   make update-apim-backend-url ENV={ENV}
   make terraform-plan-{ENV}
   make terraform-apply-{ENV}
   ```

   > **Note:** Skip step 6 only if you have verified that the LoadBalancer `EXTERNAL_IP` has not changed (e.g., a config-only upgrade with no service recreation).

The Makefile automatically reads the version from `pyproject.toml` and sets the image tag to `{VERSION}-{ENV}` (e.g., `0.2.0-dev`).

**What gets updated:**
- Both `api` and `kafka-consumer` use the same image, so both get updated together
- The Kubernetes secret is re-synced from `.env.{ENV}` on every `helm-upgrade`
- Kafka uses the official Apache Kafka image and won't change unless you modify `values-{ENV}.yaml`
- APIM backend URL must be re-pointed to the (potentially new) LoadBalancer IP via Terraform after every upgrade

### Updating Only Specific Components

**To update just Kafka version:**
```bash
# Edit helm/values-{ENV}.yaml
kafka:
  image:
    tag: "4.2.0"  # e.g., change from 4.1.0

# Apply the change
make helm-upgrade-{ENV}
```

**To update configuration (resources, replicas, etc.):**
```bash
# Edit helm/values-{ENV}.yaml
api:
  replicaCount: 3  # Scale from 1 to 3

# Apply the change
make helm-upgrade-{ENV}
```

### Rolling Back a Deployment

**1. View release history:**
```bash
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  helm history kioskbot-backend-{ENV} -n kioskbot-{ENV}
```

This shows all revisions with their status:
```
REVISION  STATUS      DESCRIPTION
1         superseded  Install complete
2         superseded  Upgrade complete
3         deployed    Upgrade complete
```

**2. Roll back to previous version:**
```bash
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  helm rollback kioskbot-backend-{ENV} -n kioskbot-{ENV}
```

**3. Roll back to specific revision number (e.g., 2):**
```bash
# Roll back to revision 2 specifically
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  helm rollback kioskbot-backend-{ENV} 2 -n kioskbot-{ENV}
```

### Upgrade vs Install

- **`helm install`** - Deploy for the first time (use `make helm-install-{ENV}`)
- **`helm upgrade`** - Update existing deployment (use `make helm-upgrade-{ENV}`)
- **`helm rollback`** - Revert to a previous version

### Uninstalling

**Uninstall the Helm release:**
```bash
# Dev
make helm-uninstall-dev

# Prod
make helm-uninstall-prod
```

**To completely clean up (optional):**
```bash
# Delete the secret too
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl delete secret kioskbot-backend-{ENV}-secrets -n kioskbot-{ENV}

# Delete the namespace (removes ALL resources in kioskbot-{ENV} namespace)
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl delete namespace kioskbot-{ENV}
```

### Troubleshooting

#### Check Pod Status
```bash
az aks get-credentials \
  --resource-group $(make terraform-output-var ENV=dev VAR=RESOURCE_GROUP_NAME) \
  --name $(make terraform-output-var ENV=dev VAR=AKS_CLUSTER_NAME) \
  --overwrite-existing

kubectl get pods -n kioskbot-{ENV}
```

#### View Logs
```bash
# API logs
kubectl logs -n kioskbot-{ENV} -l app.kubernetes.io/component=api

# Kafka logs
kubectl logs -n kioskbot-{ENV} -l app.kubernetes.io/component=kafka

# Consumer logs
kubectl logs -n kioskbot-{ENV} -l app.kubernetes.io/component=kafka-consumer
```

#### Check Services
```bash
kubectl get svc -n kioskbot-{ENV}
```

#### Check Autoscaling Status

**View HPA status:**
```bash
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl get hpa -n kioskbot-{ENV}
```

This shows current CPU/memory usage and replica count of all `kioskbot-backend-{ENV}-api` pods:
```
NAME                       TARGETS                               MINPODS   MAXPODS   REPLICAS
kioskbot-backend-{ENV}-api   cpu: 45%/70%, memory: 22%/80%        1         3         1
```

**View detailed HPA information:**
```bash
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl describe hpa kioskbot-backend-{ENV}-api -n kioskbot-{ENV}
```

> **Note:** Metrics may show `<unknown>` for the first 1-2 minutes after deployment while the metrics-server collects data.

#### Update Secrets
```bash
# Delete old secret
kubectl delete secret kioskbot-backend-{ENV}-secrets -n kioskbot-{ENV}

# Create new secret
kubectl create secret generic kioskbot-backend-{ENV}-secrets \
  --from-env-file=.env.{ENV} \
  --namespace=kioskbot-{ENV}

# Restart deployments to pick up new secrets
kubectl rollout restart deployment -n kioskbot-{ENV}
```

#### View Secrets

**List all secrets in namespace:**
```bash
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl get secrets -n kioskbot-{ENV}
```

**View secret details (base64 encoded):**
```bash
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl get secret kioskbot-backend-{ENV}-secrets -n kioskbot-{ENV} -o yaml
```

**Decode and view actual secret values:**
```bash
# All secrets decoded
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl get secret kioskbot-backend-{ENV}-secrets -n kioskbot-{ENV} -o json | \
  jq -r '.data | to_entries[] | "\(.key)=\(.value | @base64d)"'

# Single secret value
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl get secret kioskbot-backend-{ENV}-secrets -n kioskbot-{ENV} -o jsonpath='{.data.AZURE_OPENAI_API_KEY}' | base64 -d

# Pretty print all secrets
KUBECONFIG=scripts/terraform/azure/outputs/{ENV}.kubeconfig \
  kubectl get secret kioskbot-backend-{ENV}-secrets -n kioskbot-{ENV} -o json | \
  jq -r '.data | to_entries[] | "\(.key)=\(.value | @base64d)"' | sort
```

#### Preview Rendered YAML

To see what Helm will generate before deploying:

```bash
# Preview all templates
helm template kioskbot-backend-{ENV} ./scripts/helm \
  --values ./scripts/helm/values-{ENV}.yaml \
  --set api.image.repository="your-registry.azurecr.io/kioskbot-backend-api" \
  --set api.image.tag="{VERSION}-{ENV}" \
  --set kafkaConsumer.image.repository="your-registry.azurecr.io/kioskbot-backend-api" \
  --set kafkaConsumer.image.tag="{VERSION}-{ENV}"

# Preview specific template
helm template kioskbot-backend-{ENV} ./scripts/helm \
  --values ./scripts/helm/values-{ENV}.yaml \
  --show-only templates/api-deployment.yaml
```

</details>

## Docker

<details>
<summary>Click to expand</summary>

- The Docker Compose stack starts four services: `kafka`, `kioskbot-backend-api`, `kafka-consumer`, and `redis`. Redis is required by the API for session storage — the API container will wait for Redis to be healthy before starting.

- Before building the docker image: 
    - update the image version in `pyproject.toml` under the `[project]` section as `version = "x.y.z"`.  

- Build the docker image:
    - For dev containers
        ```bash 
        make build-image-dev
        ```
    - For prod containers
        ```bash 
        make build-image-prod
        ```
- Run the Docker Compose service with the image version specified in `pyproject.toml`:
    - For dev containers
        ```bash 
        make compose-up-dev
        ```
    - For prod containers
        ```bash 
        make compose-up-prod
        ```

- Stop the Docker Compose service with the image version specified in `pyproject.toml`:
    - For dev containers
        ```bash 
        make compose-down-dev
        ```
    - For prod containers
        ```bash 
        make compose-down-prod
        ```

- Push the Docker image to Azure Container Registry (use username and password from the Access keys of the container registry):
    - For dev containers
        ```bash 
        make push-image-dev
        ```
    - For prod containers
        ```bash 
        make push-image-prod
        ```

</details>

## Run the tests

<details>
<summary>Click to expand Unit tests</summary>

- Run Langfuse experiments (correctness + regression, results visible in Langfuse UI):
```bash
make unit-tests
```
Optional: set a customer via `CUSTOMER_NAME` (defaults to `DEFAULT_CUSTOMER` from `.env.*`):
```bash
CUSTOMER_NAME=quality make unit-tests
```

- Run local regression assertions only (fast, terminal output, no Langfuse):
```bash
make regression-tests
# or for a specific customer:
CUSTOMER_NAME=quality make regression-tests
```

Tests are grouped by marker:

| Marker | Make target | What it runs |
|--------|-------------|--------------|
| `langfuse` | `make unit-tests` | `run_experiment()` for regression + answerable-question correctness — results in Langfuse UI |
| `regression` | `make regression-tests` | Parametrized per-case assertions for scope, language, retrieval — terminal only, fast for debugging |

After running `make unit-tests`, log in to [Langfuse](https://cloud.langfuse.com), navigate to **Experiments**, and open the latest run to review per-item scores (scope, language, retrieval, correctness).

> **Note:** The `langfuse` tests require the Langfuse datasets to exist. Generate them first:
> - Regression cases: `make generate-chatbot-regression-cases CUSTOMER_NAME=<name>`
> - Answerable questions: `make generate-assessment-dataset CUSTOMER_NAME=<name>`

</details>


<details>
<summary>Click to expand End2End tests</summary>
Before starting the tests, make sure that the `FRONTEND_URL` and the `BACKEND_URL` are correctly set in the `env.{ENV}` files. 

E2E tests can be done on three levels with combinations of Frontend (FE) and Backend(BE) as shown below:

> <details>
> <summary><b>FE Local and BE Local</b></summary>
>
> - **One Command Setup & Test**: 
>   ```bash
>   make e2e-local2local ENV=dev
>   ```
>   Optional To run e2e tests per customer use the initialize-agent endpoint with an origin override. For instance, for innovation office use:
>   ```bash
>   make e2e-local2local ENV=dev INITIALIZE_AGENT_ORIGIN_URL="https://www.unibe.ch/universitaet/organisation/leitung_und_zentralbereich/vizerektorat_forschung_und_innovation/innovation_office/index_ger.html"
>   ```
> **Note**: Without any origin, the tests are run for the default customer.
>   This command will:
>   - Clone the frontend repository from `main` branch (first time only) or pull latest changes (if exists)
>   - Install/update frontend dependencies
>   - Install Chromium for Playwright
>   - Configure environment variables for both FE and BE
>   - Build and start the backend containers
>   - Start the frontend development server
>   - Run the E2E tests
>   - Clean up and stop the frontend server
>   - If `INITIALIZE_AGENT_ORIGIN_URL` is set, E2E appends it as `origin` to `/initialize-agent`
>
> - **Individual Commands** (for manual control):
>   - Setup FE only:
>     ```bash
>     make setup-fe-local
>     ```
>     This clones the [Frontend Repository](https://github.com/dsl-unibe-ch/kioskbot_frontend) from `main` branch (first time only), pulls latest changes (if repo exists), installs dependencies, and configures `PUBLIC_API` to match `BACKEND_URL` from `.env.dev`.
>   
>   - Setup BE only:
>     ```bash
>     make setup-be-local
>     ```
>     This installs Chromium and updates `FRONTEND_URL` in `.env.dev` to `http://localhost:5173`.
>   
>   - Stop FE server:
>     ```bash
>     make stop-fe-local
>     ```
>
> </details>

> <details>
> <summary><b>FE Local and BE Remote</b></summary>
>
> <strong>NOTE:</strong> Make sure that KafKa container is up and running locally otherwise the test fails as Kafka Broker is not available. 
>
> - **One Command Setup & Test**: Run everything with a single command:
>   ```bash
>   # For dev environment
>   make e2e-local2remote ENV=dev
>   
>   # For prod environment
>   make e2e-local2remote ENV=prod
>   ```
>   This will:
>   - Automatically detect your external IP
>   - Update AKS network security group to allow your IP
>   - Deploy/update infrastructure with Terraform
>   - Build and push Docker image to ACR
>   - Deploy/upgrade Helm chart to AKS
>   - Get AKS external IP
>   - Configure frontend to connect to remote backend
>   - Start frontend server
>   - Run E2E tests
>   - Clean up and stop frontend server
>
> - **Individual Commands** (for manual control or production):
>   - Deploy backend to AKS:
>     ```bash
>     make terraform-deploy-dev
>     # or for production
>     make terraform-deploy-prod
>     ```
>     This runs: terraform plan → apply → output → build image → push image → kubeconfig → helm upgrade → update APIM backend URL write env outputs
>   
>   - Get AKS external IP:
>     ```bash
>     make get-aks-external-ip ENV=dev
>     ```
>   - Update APIM backend URL in {ENV}.tfvars based on AKS external IP: 
>     ```bash
>     make update-apim-backend-url ENV=dev”
>     ```
>   
>   - Setup frontend for remote backend:
>     ```bash
>     make setup-fe-remote ENV=dev
>     ```
>     This configures `PUBLIC_API` and `BACKEND_URL` automatically using the AKS external IP.
>   
>   - Run tests only:
>     ```bash
>     make e2e-local2remote ENV=dev
>     ```
>
> </details>

> <details>
> <summary><b>FE Remote and BE Remote</b></summary>
>
> - **One Command Setup, Deploy & Test**: Deploy backend and run tests against remote frontend:
>   ```bash
>   # For dev environment
>   make e2e-remote2remote ENV=dev FRONTEND_URL=<frontend-url>
>   
>   # For prod environment
>   make e2e-remote2remote ENV=prod FRONTEND_URL=<frontend-url>
>   
>   # Example:
>   make e2e-remote2remote ENV=dev FRONTEND_URL=http://203.0.113.45:5173
>   ```
>   This will:
>   - Deploy/update infrastructure with Terraform
>   - Build and push Docker image to ACR
>   - Deploy/upgrade Helm chart to AKS
>   - Configure test environment with frontend and backend URLs
>   - Run E2E tests from your local machine against both remote services
>
> - **Individual Commands** (for manual control):
>   - Deploy backend to AKS:
>     ```bash
>     make terraform-deploy-dev
>     # or for production
>     make terraform-deploy-prod
>     ```
>   
>   - Get AKS external IP:
>     ```bash
>     make get-aks-external-ip ENV=dev
>     ```
>   
>   - Configure your remote frontend with the backend IP:
>     ```bash
>     # On your frontend server, set:
>     PUBLIC_API=http://<BACKEND_EXTERNAL_IP>:8000
>     ```
>   
>   - Run tests manually:
>     ```bash
>     ENV=dev PYTHONPATH=$(pwd) pytest -v tests/e2e/
>     ```
>     
>
> </details>

**Note:** Whenever the backend returns an error, the test saves the request and response details to a snapshot file in `tests/e2e/contract-snapshots` for debugging.

</details>

<details>
<summary>Click to expand Load tests</summary>

In `.env.{ENV}` you need to set the the address and port where the backend is running, as follows: 

- If your backend is running on your laptop, you should set it to `BACKEND_URL=http://localhost:8000/`. Remember to start the container prior to testing.

- If your backend is running on a Kubernetes cluster, verify that the `BACKEND_URL` is set to the remote url (this is automatically set during the deployment). 

To start a load test with 10 users, where Locust is going to add 1 users per second until it reaches the total number of users, for 3 minutes, run:
```bash
make load-tests-dev
```

Then, open your browser at http://localhost:8089 and start the test.
A chart is created after the tests are run as the following.

![plot](./.assets/load_test_example.jpeg)

Here the chart shows that for every minute, the requests continue to rise as per the predetermined test settings. Since the APIM limits are refreshed every minute, the cycle repeats every minute where initially the failure/s are low for a time period until the APIM limits are reached which causes the failure/s to rise. This is by design, as we intentionally limit the number of requests per minute to the invoke-agent endpoint to mitigate potential attacks. 

The current limits of the APIM are defined in the `scripts/terraform/azure/environments/{ENV}.tfvars.example` files with the help of the variables `apim_initialize_rate_limit_calls` and `apim_initialize_quota_calls`.

After the load test is over, you can check the events on kubernetes:
```bash
KUBECONFIG="scripts/terraform/azure/outputs/dev.kubeconfig" kubectl get events -n kioskbot-dev --sort-by='.lastTimestamp' | grep -E "(Scaled|Created|Deleted|SuccessfulCreate|SuccessfulDelete|ScalingReplicaSet)" | tail -30
```

To check the HPA status and history you can run:
```bash
KUBECONFIG="scripts/terraform/azure/outputs/dev.kubeconfig" kubectl get hpa -n kioskbot-dev && echo "" && KUBECONFIG="scripts/terraform/azure/outputs/dev.kubeconfig" kubectl describe hpa -n kioskbot-dev | grep -A 20 "Events:"
```



</details>

## Run the demo
<details>
<summary>Click to expand</summary>


- Go to the root of this project and activate the virtual environment:

```bash 
source .venv/bin/activate
```

- Run the demo (uses `DEFAULT_CUSTOMER` from `.env.*`):
```bash
make run-demo
```
- Run the demo for a specific customer:
```bash
make run-demo customer_name=quality
```

</details>


## Interact with the API
<details>
<summary>Click to expand</summary>

Session identity is managed entirely via a **`session_id` cookie** set by the backend.
The browser (or `curl --cookie-jar`) stores and re-sends the cookie automatically, so
no `session_id` field is needed in request bodies.

- Start the docker containers: 
```bash
make compose-up-dev
```

- Start a session (the backend sets a `session_id` cookie in the response):
```bash
curl -s -c cookies.txt http://127.0.0.1:8000/initialize-agent | jq .
```

- Start a session with origin (e.g. innovation office):
```bash
curl -s -c cookies.txt "http://127.0.0.1:8000/initialize-agent?origin=https://www.unibe.ch/universitaet/organisation/leitung_und_zentralbereich/vizerektorat_forschung_und_innovation/innovation_office/index_ger.html" | jq .
```

- Interact with the Agent (cookie is sent automatically via `-b cookies.txt`):
```bash
curl -s -b cookies.txt -X POST "http://127.0.0.1:8000/invoke-agent" -H "Content-Type: application/json" -d '{"text":"What is the email address of the QSE Department?"}' | jq .
```

```bash
curl -s -b cookies.txt -X POST "http://127.0.0.1:8000/invoke-agent" -H "Content-Type: application/json" -d '{"text":"Where it is located?"}' | jq .
```

- Send feedback:
```bash
curl -s -b cookies.txt -X POST "http://127.0.0.1:8000/send-feedback" -H "Content-Type: application/json" -d '{"rating":1,"comments":"Works well"}' | jq .
```

</details>


## Release process
<details>
<summary>Create a new release</summary>

1. **Freeze the main branch**: Notify the team that the main branch is frozen. No merges are allowed until the release is complete.
2. **Update version**: Update the version number in pyproject.toml. We use major.minor.patch versioning.
3. **Provision the Infrastructure for Dev Environment**: 
    1. If the infrastructure is not already present, follow the steps mentioned in [Terraform](#terraform) and in [Helm](#helm)
    2. Ensure that the index is correctly populated by using the steps mentioned in [ETL](#etl-pipeline-for-azure-search) Pipeline for Azure Search
4. **Local Tests**:
    1. **Unit Tests**: Perform tests as mentioned in the subsection **Unit tests** under [Run the tests](#run-the-tests). 
    2. **FE Local and BE Local E2E Tests**: Perform tests as mentioned in the subsection **End2End tests/ FE Local and BE Local tests** under [Run the tests](#run-the-tests)
    3. **Load Tests**: Perform tests for local backend as mentioned in the subsection **Load tests** under [Run the tests](#run-the-tests) 
5. **Remote Tests**:
    1. **FE Local and BE Remote E2E Tests**: Perform tests as mentioned in the subsection **End2End tests/ FE Local and BE Remote tests** under [Run the tests](#run-the-tests)  
    3. **Load Tests**: Perform tests for the backend on Kubernetes as mentioned in the subsection **Load tests** under [Run the tests](#run-the-tests) 
6. **Handle test results**:
    1. If tests fail: Fix issues locally, then repeat steps 3–6.
    2. If tests pass: Go ahead with the prod release. 
7. Follow the steps 4 and 5 for the **prod** environment.
8. **Create the Github Release**: Create a new release on GitHub with the same version as in `pyproject.toml`. Note that the `Generate Release Notes` workflow will generate the release notes after the new release is created.
9. **Destroy the dev environment using Terraform instructions.**
10. **Unfreeze the main branch**: Inform the team that the main branch is unfrozen and merges can resume.


</details>

## Kafka
<details>
<summary>Click to expand</summary>

- Kafka is used to stream chatbot logs in JSON format, which are then persisted to Azure Blob Storage. The target container for these logs is specified by the `AZURE_CONTAINER_STORAGE_NAME` environment variable.

- Each log entry produced by `/invoke-agent` includes two ISO-8601 timestamps:
  - `request_received_at` — when the backend received the user's message (equivalent to when the user clicked send)
  - `response_generated_at` — when the agent finished generating the answer

- The Kafka broker and Kafka consumer are both defined as services in the Docker Compose file. To start these services, follow the instructions in the [Docker](#docker) section.

- To inspect messages in the Kafka broker queue, run:

```bash
docker exec -it kioskbot-backend-dev-kafka-1 /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9094 --topic chatbot_logs --from-beginning
```

</details>

## Others
<details>
<summary>Click to expand</summary>

- Name the branch with the name of the ticket you are working on. For instance, if you are working on the `KB-3` ticket, name the branch `KB-3`:

```bash 
git checkout -b KB-3
```

- When committing changes to your branch, use the key in your commit message to link those commits to the development panel in your Jira work item. For example: 

```bash
git commit -m "KB-3 <summary of commit>"
```

</details>