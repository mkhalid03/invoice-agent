# InvoiceAgent

I built InvoiceAgent to automate my monthly invoicing while exploring AI agents and MCP.

It fetches billable hours from Hubstaff, checks invoice history in Google Sheets, generates a PDF and creates a Gmail draft. You get a review notification and send the invoice yourself. The next scheduled run updates the invoice status in Google Sheets.

Built with Python, Ollama, OpenAI Agents SDK and custom MCP servers. The agent chooses the tools; Python handles financial calculations and validation.

![InvoiceAgent workflow](assets/flowchart.png)

## Getting started

You need macOS or Linux, Python 3.15+, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Ollama](https://ollama.com/download), Hubstaff and a Gmail account that supports App Passwords.

```bash
git clone https://github.com/mkhalid03/invoice-agent.git
cd invoice-agent
uv sync
cp -n .env.example .env
mkdir -p secrets
chmod 600 .env
chmod 700 secrets
ollama pull gpt-oss:20b
```

Open Ollama or run `ollama serve`. You can change `OPENAI_MODEL` in `.env` to another tool-capable model suitable for your hardware.

### 1. Hubstaff

1. Open [Personal access tokens](https://developer.hubstaff.com/account/personal-access-tokens) and sign in.
2. Create a token with the `hubstaff:read` scope and set `HUBSTAFF_PERSONAL_ACCESS_TOKEN` in `.env`.
3. Run the following to find your organization ID:

```bash
uv run python - <<'PY'
from integrations.hubstaff.client import HubstaffClient

for org in HubstaffClient().get_all("organizations", "organizations"):
    print(org["id"], org["name"])
PY
```

Set `HUBSTAFF_ORGANIZATION_ID` in `.env`. Leave the cached access token and expiry fields empty initially. InvoiceAgent refreshes and saves the tokens automatically; keep the updated token.

### 2. Google Sheets

Create a [Google Sheet](https://sheets.new) with a worksheet named `Invoices` and these four headers:

| invoice_id | billing_period | hours | status |
| --- | --- | --- | --- |
| 1 | 2026-11 | 40 | Paid |

The row is an example only. Leave the sheet empty below the headers to start at invoice #1, or import your real invoice history to continue numbering. Format column B as **Plain text**.

Create a dropdown for column D using **Data → Data validation**:

| Status | Meaning |
| --- | --- |
| Draft | Invoice reserved |
| Sending | Gmail draft creation in progress |
| Prepared | Gmail draft ready for review |
| Sent | Email sent manually |
| Paid | Payment received (set manually) |
| Failed | Manual review required |

**Connect the spreadsheet:**

1. Create a project in [Google Cloud Console](https://console.cloud.google.com/) and enable the [Google Sheets API](https://console.cloud.google.com/apis/library/sheets.googleapis.com).
2. Go to [IAM & Admin → Service Accounts](https://console.cloud.google.com/iam-admin/serviceaccounts) and create a service account. No project-wide IAM role is needed.
3. Under **Keys → Add key → Create new key**, choose JSON. Save it as `secrets/google-service-account.json`.
4. Share the spreadsheet with the `client_email` from the JSON file as an **Editor**.
5. Copy the ID from the spreadsheet URL (`/spreadsheets/d/SPREADSHEET_ID/edit`) and update `.env`:

```dotenv
GOOGLE_SPREADSHEET_ID=your_spreadsheet_id
GOOGLE_WORKSHEET_NAME=Invoices
GOOGLE_SERVICE_ACCOUNT_FILE=secrets/google-service-account.json
```

```bash
chmod 600 secrets/google-service-account.json
```

### 3. Gmail

Enable [2-Step Verification](https://myaccount.google.com/security), create an [App Password](https://myaccount.google.com/apppasswords) and update `.env`:

```dotenv
SMTP_USERNAME=your-email@gmail.com
SMTP_FROM_EMAIL=your-email@gmail.com
SMTP_PASSWORD=your_app_password
INVOICE_REVIEW_EMAIL=your-email@gmail.com
INVOICE_CLIENT_EMAIL=client@example.com
```

Use a different email address for the client and review recipient. For testing, use another account you own. Gmail uses IMAP for drafts and sent-email checks, and SMTP for review notifications. No Gmail API or OAuth setup is needed. The code expects English Gmail folder names (`[Gmail]/Drafts` and `[Gmail]/Sent Mail`).

### 4. Invoice details

Fill in the remaining `INVOICE_*` settings in `.env`: hourly rate, client, sender and bank details. Use comma-separated addresses. The default invoice is for software development services in USD with zero tax; adjust it to your billing requirements.

Optional: place [DejaVu Sans](https://dejavu-fonts.github.io/Download.html) regular and bold font files (`DejaVuSans.ttf`, `DejaVuSans-Bold.ttf`) in `assets/fonts/`. Otherwise, the PDF uses Helvetica.

## Usage

```bash
uv run app.py                       # Preview PDF only
uv run app.py --draft               # Create Gmail draft and notify you
uv run app.py --scheduled           # Check sent invoices and prepare a draft if needed
uv run app.py --scheduled --debug   # Detailed local logs
```

Start with preview mode. Open [Gmail Drafts](https://mail.google.com/mail/u/0/#drafts) after creating a draft, review the invoice and press Send. Scheduled mode matches the sent email by recipient, subject and attachment filename.

InvoiceAgent handles one client and one invoice per month. It uses the previous completed month's billable hours across the selected organization, rounded to the nearest hour (30 minutes rounds up). It does not automatically backfill missed months or send recurring reminders. Use a dedicated sheet and Gmail account; run only one copy against the same history.

## Automation on macOS

After testing scheduled mode, run this once from the project root. Ensure Ollama starts at login.

```bash
PROJECT_DIR="$(pwd -P)"
UV_PATH="$(command -v uv)"
PLIST="$HOME/Library/LaunchAgents/com.invoice-agent.plist"

mkdir -p "$HOME/Library/LaunchAgents" logs

cat > "$PLIST" <<EOF_PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>com.invoice-agent</string>
    <key>ProgramArguments</key>
    <array>
        <string>$UV_PATH</string>
        <string>run</string>
        <string>--no-sync</string>
        <string>app.py</string>
        <string>--scheduled</string>
    </array>
    <key>WorkingDirectory</key><string>$PROJECT_DIR</string>
    <key>RunAtLoad</key><true/>
    <key>StartInterval</key><integer>900</integer>
    <key>StandardOutPath</key><string>$PROJECT_DIR/logs/scheduler.log</string>
    <key>StandardErrorPath</key><string>$PROJECT_DIR/logs/scheduler-error.log</string>
</dict>
</plist>
EOF_PLIST

plutil -lint "$PLIST" && launchctl bootstrap "gui/$(id -u)" "$PLIST"
```

Runs at login and every 15 minutes while your Mac is awake. The LLM starts only when invoice preparation is needed. You can send an existing Gmail draft even when your Mac is off.

```bash
# Check status
launchctl print "gui/$(id -u)/com.invoice-agent"

# Disable automation
launchctl bootout "gui/$(id -u)/com.invoice-agent"
rm "$HOME/Library/LaunchAgents/com.invoice-agent.plist"
```

## Development

```bash
uv run python -m unittest discover -s tests -v
```

PDFs are saved in `output/` and logs in `logs/`.

If an invoice is stuck in `Sending` or `Failed`, or its draft is missing, check Gmail Drafts and Sent before resetting it to `Draft`. Never reset an already sent invoice.

Keep `.env`, credentials, PDFs and logs private. Debug logs may contain invoice details.
