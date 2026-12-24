# TransferWorth on Azure Container Apps and Neon

Use this configuration for development and demonstrations. Review data rights and the subscription terms before any commercial deployment.

## Costs and availability

- Start at [Azure for Students](https://azure.microsoft.com/free/students/). Follow academic verification through the school inbox, finish activation and confirm **Azure for Students** is active under Subscriptions. A verification email by itself does not create the subscription. Leave spending protection on.
- Check your individual **Free services** allowances before creating resources. Microsoft lists a Standard container registry for eligible new accounts for 12 months. The registry continues to exist while the app sleeps. Registry, build, network or compute use outside allowances may consume credit. Review Cost Management and remove the resource group before the benefit expires if the pilot is over.
- The [Consumption plan](https://learn.microsoft.com/azure/container-apps/billing) scales from zero to one replica. Azure starts the app on an incoming HTTPS request. First requests can be slow. The app has no dependency on a running laptop.
- [Neon Free](https://neon.com/pricing) is a separate service with compute and storage quotas. It can suspend idle compute. Keep the project separate from other apps and confirm available backup and recovery options before inviting users.

## Database provisioning

Use a dedicated Neon PostgreSQL 16 project, with database `transferworth` and owner `transferworth_owner`. Run the trusted qualified model and local setup first so that `.pilot` is private. For initial provisioning only, save the direct owner connection URI from Neon in `.pilot/neon-owner.url`. Keep it out of shell arguments and Git. Use the non-pooler endpoint for the session advisory lock.

```powershell
.venv/Scripts/python.exe -m scripts.prepare_neon
```

The script migrates the new database, seeds reference data on first use, creates a viewer in Internal Demo and checks a restricted runtime role. Remove the temporary owner URL after success. The private directory `.pilot/azure` holds the separate club login in `credentials.json` and service secrets in `runtime.json`. Retain them securely for updates. The web service uses certificate and hostname verification and a role restricted to reference and account reads plus reading and inserting audit records. Schema changes and user provisioning require a separate administrative session. No owner URL or bootstrap password goes to the app.

## Build and deploy

Use Azure CLI with Bicep, Python 3.12 or newer and Git. From the project root, use the CLI that holds your student sign-in. The optional local CLI installation uses this profile.

```powershell
$env:AZURE_CONFIG_DIR = (Resolve-Path .pilot/azure).Path
.\.pilot\azcli\bin\az.cmd login
.venv/Scripts/python.exe -m scripts.deploy_azure --location southeastasia
```

With a system installation, use `az login` and the regular CLI profile. The preflight requires an enabled student subscription, an active spending limit and an allowed region. Use an allowed region near Neon if Southeast Asia is unavailable. Inspect the two Bicep files before applying. The build uses the committed HEAD and a limited list of paths. Check that the correct branch and image inputs are committed.

```powershell
.venv/Scripts/python.exe -m scripts.deploy_azure --location southeastasia --apply
```

Azure provisions the tagged `transferworth-student` resource group, private image registry, pull-only managed identity and Consumption environment. If cloud builds are unavailable on the subscription, start Docker Desktop in Linux container mode and add `--local-build`. The app receives its secrets through secure ARM parameters. The origin is the Azure HTTPS hostname. The registry admin login, insecure ingress, demo login, retraining and startup migrations are disabled. The environment does not provision a Log Analytics workspace.

Check the URL printed after deployment with the cloud viewer password at the prompt.

```powershell
.venv/Scripts/python.exe -m scripts.check_deployment --url https://YOUR-APP-HOST --username pilot-analyst
```

This creates a real test projection in the internal workspace. Check sign-in, search, forecast, saved report and sign-out in the browser. A successful template build alone is insufficient. Redeploy using the same group and region after committing updates. For rollback, redeploy a previously tested commit after checking database compatibility. Monitor application health and configure alerting and external rate limits before client access. Removing the Azure group leaves the Neon project intact.
