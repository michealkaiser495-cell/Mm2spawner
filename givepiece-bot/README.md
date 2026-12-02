# givepiece-bot

`/givepiece user:@someone` in the watched channel → the **next** message anyone sends there
is DMed to that user as:

```
here's ur pieces @someone
<the message text>
```

with any attached files re-uploaded. Files over 10 MiB are sent as links. The bot reacts ✅ on
the message it forwarded, or replies in the channel if the DM failed (for example, closed DMs).
Running `/givepiece` again before a message arrives replaces the pending target.

Watched channel: `1572375855886499891` (#general in "stock"). You can override it with the
`GIVEPIECE_CHANNEL_ID` env var.

## One-time setup
Developer Portal → your app → **Bot** → turn on **Message Content Intent** → Save.
Without it, Discord rejects the login with `close 4014: Disallowed intent(s)`.

## Token
The token is never stored in this repo. The bot checks these sources, in order:
1. `DISCORD_TOKEN` env var
2. `token.txt` next to the exe
3. a token baked in at build time (`-ldflags "-X main.embeddedToken=..."`)

## Build (single exe, works from Linux or Windows)
```
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags "-s -w -X main.embeddedToken=YOUR_TOKEN" -o givepiece-bot.exe .
```
