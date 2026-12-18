from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def test_production_compose_keeps_app_and_database_ports_private():
    compose = (ROOT / "docker-compose.prod.yml").read_text()
    assert "${GHCR_IMAGE_PREFIX:?Set GHCR_IMAGE_PREFIX}/backend" in compose
    assert "${GHCR_IMAGE_PREFIX:?Set GHCR_IMAGE_PREFIX}/frontend" in compose
    assert '"80:80"' in compose
    assert '"443:443"' in compose
    assert '"8000:8000"' not in compose
    assert '"3000:3000"' not in compose
    assert '"5432:5432"' not in compose


def test_deployment_scripts_have_valid_bash_syntax():
    for script in (
        "scripts/deploy-ec2.sh",
        "scripts/backup-postgres.sh",
        "scripts/restore-postgres.sh",
    ):
        result = subprocess.run(
            ["bash", "-n", str(ROOT / script)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr


def test_nginx_configuration_proxies_api_and_hides_metrics():
    bootstrap = (ROOT / "infra/deployment/nginx/opspilot-bootstrap.conf").read_text()
    tls = (ROOT / "infra/deployment/nginx/opspilot-https.conf").read_text()
    assert "proxy_pass http://backend:8000" in bootstrap
    assert "proxy_pass http://frontend:3000" in bootstrap
    assert "location = /metrics { return 404; }" in bootstrap
    assert "ssl_certificate" in tls
    assert "return 301 https://$host$request_uri" in tls
