# Job Agent

**Assignment option:** Option 6, own use case.

A small job search app deployed with Terraform and Docker. You describe the job you want in plain words, with optional city, remote and employment-type filters. A search agent (Claude API with web search) finds open postings, and a match agent scores each one from 0 to 100 against a candidate profile. Searches and results are saved in PostgreSQL.

Without an Anthropic API key the app runs in demo mode with a small set of sample jobs, so it can be tested for free and gives the same results every time.

## Industry application

Recruiting and job-search automation is a common place for AI agents. This project shows the infrastructure behind one: a stateless app tier and a stateful database tier on a private network, persistent storage, configuration mounted from the host, and an automated end-to-end test. The same setup is the base for a CI/CD pipeline in the final project.

## How it is built

| Part | Implementation |
|---|---|
| Containers | `app` (Flask + gunicorn, search and match agents) and `db` (PostgreSQL 16) |
| Network | `job-net` (`docker_network`). The app connects to the database by name: `db:5432` |
| Named volume | `job-db-data` keeps the database data when the `db` container is recreated |
| Bind mount | `config/` is mounted read-only into `app` at `/config` (candidate profile for scoring) |
| Secrets | `db_password` and `anthropic_api_key` are Terraform variables set in `terraform.tfvars` (not in Git) |
| Only the app is published | `127.0.0.1:8080`; the database has no published port |

## Deploy

Requirements: Docker Desktop, Terraform, Python 3.

```bash
cd terraform
cat > terraform.tfvars <<'VARS'
db_password       = "choose-a-password"
anthropic_api_key = ""        # empty = demo mode
VARS

terraform init
terraform fmt
terraform validate
terraform plan
terraform apply

docker ps
docker network inspect job-net
```

Open http://127.0.0.1:8080

## Test

From the project root:

```bash
./test.sh                  # health (app -> db by name), search + scoring, read back from the database
./test.sh --persistence    # also removes the db container, recreates it with Terraform
                           # and checks the saved search is still there
docker exec app cat /config/profile.yaml   # bind mount is visible inside the container
```

The script exits with a non-zero code if any check fails.

## Destroy

```bash
cd terraform
terraform plan       # expected: No changes
terraform destroy
```

## Layout

```
app/          Flask app, agents, templates, Dockerfile
config/       profile.yaml used by the match agent
terraform/    main.tf (Docker provider: network, volume, images, containers)
test.sh       end-to-end test
```
