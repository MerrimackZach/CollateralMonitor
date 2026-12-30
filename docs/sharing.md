# Sharing the app through a tunnel

How to let someone outside your network use the app while it runs on your Mac, with nothing hosted anywhere else.

## How it works

A **Cloudflare Quick Tunnel** is a small program, `cloudflared`, that runs on your Mac and opens an outgoing connection to Cloudflare. Cloudflare gives it a random address like `https://four-random-words.trycloudflare.com` and passes anyone who visits that address through to your Mac's port 8000. Nothing on your router or firewall changes, and Postgres stays reachable only from your Mac.

The API also serves the built dashboard (`api/app/dashboard.py`), so that one address carries the page and its data.

A visitor passes **two locks**:
1. **Cloudflare's email check** (`--allowed-mail`): only the email addresses you list can open the page at all, after typing a code Cloudflare emails them.
2. **The app's own sign-in:** an account you made for them, which sees only the read-only demo firms and any firm they create themselves.

## Rules while a tunnel is open

- **Demo data only.** The data sits on your Mac, so don't have any real firm's cases loaded, and ask the visitor not to upload real client data through the Import tab.
- **The address lasts only while the tunnel runs.** Stop the tunnel and the address dies; the next run gets a new one.
- **Your Mac must stay on and awake.** Quick Tunnels are free and need no account, but come with no uptime guarantee: fine for a review, not for something people rely on.
- **Everything is logged.** `docker compose exec api python -m app.audit --user THEIR-EMAIL` shows what they opened.

## One-time setup

```bash
brew install cloudflared                  # the tunnel program (or download it from Cloudflare's site)
cd web && npm run build && cd ..          # build the dashboard into web/dist
docker compose up -d                      # the API picks up web/dist and serves it at /
```

Check it: open http://localhost:8000 and you should see the sign-in page, served by the API instead of Vite.

**After any dashboard change,** run `npm run build` again, then `docker compose restart api`.

## An account for the visitor

```bash
docker compose exec api python -m app.users create their.name@firm.com
```

This makes an **analyst** (the default role): they can see the demo firms but not change them, and can't approve assumptions or read the audit log. Send them the password some other way than the link: a phone call or text, not the same email.

When the review is over: `docker compose exec api python -m app.users disable their.name@firm.com`.

## Each time you share

In one terminal window:

```bash
caffeinate -dis cloudflared tunnel --url http://localhost:8000 --allowed-mail their.name@firm.com
```

- `caffeinate -dis` keeps the Mac and its screen awake for as long as the command runs.
- `--allowed-mail` can be repeated for more people.

Look for the boxed `https://...trycloudflare.com` address in the output and send it to them. They open it, type their email, enter Cloudflare's code, then sign in to the app.

**To stop:** press Ctrl+C in that window. The address stops working at once.
