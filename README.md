# bill4us

A Python WhatsApp agent (`neonize`) that collects monthly electricity, gas, and water bills, splits them among housemates, and posts the summary to a WhatsApp group chat.

## Setup

1. Copy the example config files and fill in your values:
   ```bash
   cp .env.example .env
   cp config.example.toml config.toml
   ```
   * **`.env`**: `WHATSAPP_GROUP_JID`, `WHATSAPP_ADMIN_NUMBERS`, `OCTOPUS_API_KEY`, `OCTOPUS_ACCOUNT_NUMBER`.
   * **`config.toml`**: Housemates (optional `cover_surplus = true` on one person to absorb rounding pennies) and per-utility modes (`"api"`, `"fixed"`, or `"manual"`).

2. Link WhatsApp and find your group JID:
   ```bash
   uv run bill4us --list-groups
   ```
   Scan the QR code in your terminal and copy your group's `@g.us` JID into `WHATSAPP_GROUP_JID` in `.env`.

3. Test locally without sending to WhatsApp:
   ```bash
   uv run bill4us --dry-run
   ```

## Commands (DM Only)

Send commands in a **private DM** to the bot (group messages are ignored):

* `!addbill <electricity|gas|water> <amount> [YYYY-MM]` — Log/update a bill (also updates the ongoing plan for `fixed` utilities).
* `!away <name> <days> [YYYY-MM]` — Log days away for electricity splitting (`0` clears).
* `!preview [YYYY-MM]` — Preview the monthly summary in DM.
* `!sendbills [YYYY-MM]` — Post the summary to your configured WhatsApp group.
* `!groups` — List joined groups and their JIDs.
* `!help` — Show available commands.
* Forward a **PDF bill** in DM to extract and save the amount.

## Run with Docker / Portainer

Set your GHCR image in `docker-compose.yml`, link WhatsApp once (`docker compose run --rm bill4us uv run bill4us --list-groups`), then run:

```bash
docker compose up -d
```

## Tests

```bash
uv run pytest -v
```
