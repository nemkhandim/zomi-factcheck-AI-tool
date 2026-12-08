# Putting Zomi Fact-Check online (free server)

Stage 1 (showcase): an **Oracle Cloud Always Free** server + a free **DuckDNS** address.
Stage 2 (later): the same steps on a paid server with your own domain.

What runs on the server (see `docker-compose.yml`):

| Service  | What it is                 | Address                                   |
|----------|----------------------------|-------------------------------------------|
| web      | the chat app (`app.py`)    | `https://YOURNAME.duckdns.org`            |
| reviewer | the dashboard (`reviewer.py`) | `https://review.YOURNAME.duckdns.org`  |
| caddy    | HTTPS for both             | -                                         |

Your private data (`data/`, `.env`) never goes into the image or to GitHub. It lives only on the server.

---

## Step 0 - Add the deployment files to the project (on your Mac)

Put these files in the **project folder** (next to `app.py`):

- `Dockerfile`, `docker-compose.yml`, `Caddyfile`, `.dockerignore`, `DEPLOY.md`
- `.streamlit/config.toml` (if you already have one, add the missing lines to yours)

Add one line to your `.env`:

```
APP_DOMAIN=localhost
```

Commit and push:

```
git add Dockerfile docker-compose.yml Caddyfile .dockerignore DEPLOY.md .streamlit/config.toml
git commit -m "Deployment files"
git push
```

## Step 1 - Test on your Mac first (about 20 minutes)

1. Install **Docker Desktop** for Mac (Apple Silicon) and start it.
2. In Terminal, in the project folder:

   ```
   docker compose build
   docker compose run --rm -p 8501:8501 web
   ```

   The first build takes 10-15 minutes (it downloads packages and the embedding model).
3. Open `http://localhost:8501` and ask one known claim and one new claim.
4. Stop with `Ctrl + C`.

If this works, the server will work too (same image, same files).

## Step 2 - Create the free server (Oracle Cloud)

1. Sign up at **cloud.oracle.com** (a card is needed for identity; there is a small temporary hold).
   Choose a **home region** close to you that offers **Ampere A1**, e.g. Singapore or Tokyo.
2. Menu -> **Compute -> Instances -> Create instance**:
   - Image: **Ubuntu 24.04**
   - Shape: **Ampere -> VM.Standard.A1.Flex**, **2 OCPU, 12 GB memory**
   - SSH keys: **Generate a key pair** -> **download the private key** (keep it safe, e.g. `~/.ssh/oracle_zomi.key`)
   - Create. If it says *out of capacity*, try another availability domain or try again later.
3. Note the instance's **Public IP address**.
4. Open the web ports: instance page -> **Subnet** -> **Security List** -> **Add Ingress Rules**:
   - Source `0.0.0.0/0`, TCP, destination port **80**
   - Source `0.0.0.0/0`, TCP, destination port **443**

## Step 3 - Free address (DuckDNS)

1. Go to **duckdns.org**, sign in, create a subdomain, e.g. `zomifactcheck`.
2. Put the server's **Public IP** in the `current ip` field -> **update ip**.

`review.zomifactcheck.duckdns.org` works automatically (DuckDNS points all sub-names to the same IP).

## Step 4 - Prepare the server

On your Mac:

```
chmod 400 ~/.ssh/oracle_zomi.key
ssh -i ~/.ssh/oracle_zomi.key ubuntu@SERVER_IP
```

Now you are on the server. Run these one by one:

```
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
exit
```

(The first three lines open ports 80/443 in the server's own firewall - Oracle's Ubuntu blocks them by default.
`exit` logs you out so the Docker permission takes effect.)

## Step 5 - Put the app on the server

Log in again: `ssh -i ~/.ssh/oracle_zomi.key ubuntu@SERVER_IP`

1. **Get the code** (your repo is private, so GitHub asks for a login: use your GitHub username and a
   **personal access token** as the password - GitHub -> Settings -> Developer settings -> Personal access tokens):

   ```
   git clone https://github.com/YOUR_ACCOUNT/YOUR_REPO.git zomi_factcheck
   cd zomi_factcheck
   ```

2. **Create `.env` by hand** (never copy it through chat or GitHub):

   ```
   nano .env
   ```

   Type the same keys as on your Mac, plus:

   ```
   APP_DOMAIN=zomifactcheck.duckdns.org
   DEBUG_MODE=false
   USE_EXAMPLE_DATA=false
   ```

   Save: `Ctrl + O`, `Enter`, `Ctrl + X`.

3. **Copy your data from the Mac** (open a **second Terminal window on your Mac**, in the project folder):

   ```
   ssh -i ~/.ssh/oracle_zomi.key ubuntu@SERVER_IP "mkdir -p zomi_factcheck/data"
   scp -i ~/.ssh/oracle_zomi.key data/checked_facts.jsonl data/glossary.csv data/dictionary.csv data/translation_pairs.csv data/grammar.md ubuntu@SERVER_IP:zomi_factcheck/data/
   ```

   Only these files. The `.db` files (chats, memory, review queue) and `uploads/` start empty on the server,
   so your test chats are not published.

## Step 6 - Start it

Back in the server window:

```
cd ~/zomi_factcheck
docker compose up -d --build
```

The first build takes 10-20 minutes. Then check:

```
docker compose ps
docker compose logs -f web
```

(`Ctrl + C` leaves the logs; the app keeps running.)

Open **https://zomifactcheck.duckdns.org** - the first visit may take a minute while Caddy gets the
HTTPS certificate. The first question builds the search index once (about a minute).
The reviewer is at **https://review.zomifactcheck.duckdns.org**.

## Step 7 - Check list

- [ ] Chat app opens with HTTPS (lock icon), no "Testing mode" banner
- [ ] A known claim is answered (~10 s), a new claim (~30 s)
- [ ] Reviewer opens and asks for the password
- [ ] `docker compose restart` -> the app comes back by itself

## Updating the app later

On your Mac: commit and push. On the server:

```
cd ~/zomi_factcheck
git pull
docker compose up -d --build
```

## If something goes wrong

| Problem | Check |
|---------|-------|
| Page does not open at all | DuckDNS IP correct? Ports 80/443 open in the Security List **and** Step 4's `iptables` lines done? |
| "Certificate" / HTTPS error | Wait 1-2 minutes, then `docker compose logs caddy` |
| App error | `docker compose logs web` (look for `MODEL NOT FOUND` / `OUT OF CREDIT`) |
| Build stops on the server | Copy the last 20 lines of the output and ask for help |
