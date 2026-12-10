$ErrorActionPreference = 'Stop'
$vhosts = docker compose exec -T rabbitmq rabbitmqctl -q list_vhosts name
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect test broker' }
if ($vhosts -notcontains 'codescope-it') {
    docker compose exec -T rabbitmq rabbitmqctl add_vhost codescope-it
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create test vhost' }
}
docker compose exec -T rabbitmq rabbitmqctl set_permissions -p codescope-it codescope '.*' '.*' '.*'
if ($LASTEXITCODE -ne 0) { throw 'Cannot set test vhost permissions' }
