# Deploy TransportOS on Oracle Cloud Always Free

Runs the whole stack (website, API, PostgreSQL + PostGIS, Redis, background jobs) on one free, always-on server. No sleeping, so no 50-second wake-up wait.

**You need:** an Oracle Cloud account (card required for sign-up; Always Free resources are not charged), and a computer with a terminal (Windows: PowerShell; Mac/Linux: Terminal).

---

## 1. Create the Oracle account

1. Go to <https://www.oracle.com/cloud/free/> → **Start for free**.
2. **Home region:** pick **India West (Mumbai)** or **India South (Hyderabad)**. This cannot be changed later.

## 2. Create the server

1. Console → **Compute → Instances → Create instance**.
2. **Image:** Canonical **Ubuntu 24.04**.
3. **Shape:** *Change shape* → **Ampere** → `VM.Standard.A1.Flex` → **2 OCPU, 12 GB memory** (free allowance is up to 4 OCPU / 24 GB in total).
4. **SSH keys:** *Generate a key pair for me* → **Save private key** (keep this file safe).
5. **Create**. Note the **Public IP address** shown when it is running.

> **"Out of capacity"?** This is common for free ARM servers. Try another *Availability domain* in the same form, or retry later (early morning IST often works).

## 3. Open port 3000 in Oracle's network (skip if you use Cloudflare Tunnel, step 6)

Instance page → **Subnet** link → **Security Lists** → *Default Security List* → **Add Ingress Rules**:

| Source CIDR | IP Protocol | Destination port |
|---|---|---|
| `0.0.0.0/0` | TCP | `3000` |

## 4. Connect to the server

Mac / Linux:

```bash
chmod 600 ~/Downloads/ssh-key-*.key
```

```bash
ssh -i ~/Downloads/ssh-key-*.key ubuntu@YOUR_PUBLIC_IP
```

Windows (PowerShell):

```powershell
ssh -i $HOME\Downloads\ssh-key-XXXX.key ubuntu@YOUR_PUBLIC_IP
```

## 5. Install and start TransportOS (on the server)

```bash
curl -fsSL https://raw.githubusercontent.com/GuneshYeole07/TransportOS/main/deploy/oracle/setup.sh -o setup.sh
```

```bash
bash setup.sh --demo
```

The first build takes about 5–15 minutes. When it prints **Done**, open `http://YOUR_PUBLIC_IP:3000` on your computer or phone and sign in as `owner@demo.transportos.in` / `Demo@12345`.

The script generates a random database password and app secret, stored only on the server in `/opt/transportos/.env` and `/opt/transportos/backend/.env`.

## 6. Optional: HTTPS with your own domain (Cloudflare Tunnel)

Recommended for real use: gives `https://`, hides the server's IP, and lets the driver app capture GPS location on phones (browsers only allow location on HTTPS).

Needs a domain added to your (free) Cloudflare account.

1. Cloudflare dashboard → **Zero Trust → Networks → Tunnels → Create a tunnel** → *Cloudflared* → name it `transportos`.
2. Copy the **token** (the long string after `--token` in the install command). Do not install anything on the server; Docker runs it.
3. **Public hostname:** e.g. `transportos.yourdomain.com` → Service **HTTP** → URL `web:3000` → Save.
4. On the server, first time:

```bash
bash setup.sh --demo --tunnel-token PASTE_TOKEN --url https://transportos.yourdomain.com
```

   If you already ran setup without a tunnel, edit the settings instead, then rerun:

```bash
cd /opt/transportos && nano .env
```

   (set `CLOUDFLARE_TUNNEL_TOKEN=...` and `WEB_BIND=127.0.0.1`), then:

```bash
nano backend/.env
```

   (set `TOS_PUBLIC_BASE_URL=https://transportos.yourdomain.com` and `TOS_COOKIE_SECURE=true`), then:

```bash
bash ~/setup.sh
```

Then remove the port 3000 rule from step 3.

## 7. Keep the free server from being reclaimed

Oracle may reclaim Always Free servers that stay almost idle for a week. To avoid this, upgrade the account to **Pay As You Go** (Billing → Upgrade). Always Free resources stay free after upgrading; set a **budget alert** (Billing → Budgets) at a small amount so you are told if anything ever costs money.

## Everyday commands (on the server)

Update to the latest code:

```bash
bash ~/setup.sh
```

View logs:

```bash
cd /opt/transportos && sudo docker compose logs -f --tail 100
```

Back up the database:

```bash
cd /opt/transportos && sudo docker compose exec -T db pg_dump -U postgres transportos | gzip > ~/transportos-$(date +%F).sql.gz
```

Reset to fresh demo data (**wipes everything**):

```bash
bash ~/setup.sh --reseed
```

## Known limits

- Messages (email/WhatsApp) stay in sandbox mode until you add provider credentials in **Integrations**.
- Uploaded documents are stored on the server's disk (Docker volume). Back it up, or switch to Cloudflare R2 storage for production.
- This setup has not been security-reviewed for production use.
