# Deploying LoanLens

One Linux server runs everything with `docker-compose.prod.yml`. Caddy gets the HTTPS
certificate by itself. Prices and limits below were checked in December 2026; check them again.

## Choose a server

| Option | Cost | Notes |
|---|---|---|
| Oracle Cloud Always Free, Ampere A1 (2 OCPU, 12 GB) | Free | Needs a card to sign up. Capacity is not always available, and idle instances can be reclaimed. |
| A paid VPS with 4 GB RAM (for example OVH VPS-1, or Hetzner CX23) | About €5 to €6 a month | Predictable. Hetzner's CX23 was often out of stock. |

The app never sleeps on either, so reviewers do not wait for it to wake.

## 1. Create the server

Ubuntu 24.04. Allow inbound TCP 22, 80 and 443 in the provider's firewall. Oracle's Ubuntu
images also block ports on the server itself:

```sh
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

## 2. Point a name at it

Use a domain you own, or a free subdomain (for example from DuckDNS), with an A record for the
server's public IP.

## 3. Install and start

```sh
curl -fsSL https://get.docker.com | sudo sh
git clone https://github.com/ragbendra/LoanLens.git && cd LoanLens
cat > .env <<END
DOMAIN=your-name.example.org
SECRET_KEY=$(openssl rand -base64 48 | tr -d '\n=+/')
POSTGRES_PASSWORD=$(openssl rand -base64 24 | tr -d '\n=+/')
REPO_URL=https://github.com/ragbendra/LoanLens
END
sudo docker compose -f docker-compose.prod.yml up -d --build
```

## 4. Check it

- `https://your-name.example.org/healthz` shows both checks `true`.
- In a private window, the sample button leads to a dashboard with findings.

## Update later

```sh
git pull && sudo docker compose -f docker-compose.prod.yml up -d --build
```

## Logs

```sh
sudo docker compose -f docker-compose.prod.yml logs -f web worker
```

HSTS is set to one day. Once HTTPS works reliably, raise it with `HSTS_SECONDS`.
