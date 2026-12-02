// givepiece-bot: /givepiece <user> arms the bot; the next message posted in the
// configured channel is DMed to that user as "here's ur pieces @user" plus the
// message text and any attached files.
package main

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
	"unicode/utf8"

	"github.com/bwmarrin/discordgo"
)

// Set at build time with: -ldflags "-X main.embeddedToken=..."
// Never commit a real token to this file.
var embeddedToken = ""

const (
	// Channel the bot watches. Its server ("stock") is resolved from it at startup.
	defaultChannelID = "1572375855886499891"

	// Discord's default per-request upload limit for bots (10 MiB).
	maxUploadBytes   = 10 << 20
	maxFilesPerMsg   = 10
	maxMessageLength = 2000
)

type pending struct {
	targetID string
	byID     string
	armedAt  time.Time
}

type bot struct {
	channelID string
	guildID   string

	mu   sync.Mutex
	next *pending

	http *http.Client
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "ERROR:", err)
		fmt.Fprintln(os.Stderr, "Press Enter to close...")
		bufio.NewReader(os.Stdin).ReadString('\n')
		os.Exit(1)
	}
}

func loadToken() (string, error) {
	if t := strings.TrimSpace(os.Getenv("DISCORD_TOKEN")); t != "" {
		return t, nil
	}
	// token.txt next to the exe overrides the embedded token (lets you reset
	// the token in the Developer Portal without rebuilding).
	if exe, err := os.Executable(); err == nil {
		if b, err := os.ReadFile(filepath.Join(filepath.Dir(exe), "token.txt")); err == nil {
			if t := strings.TrimSpace(string(b)); t != "" {
				return t, nil
			}
		}
	}
	if t := strings.TrimSpace(embeddedToken); t != "" {
		return t, nil
	}
	return "", errors.New("no bot token: set DISCORD_TOKEN, put token.txt next to the exe, or build with -ldflags \"-X main.embeddedToken=...\"")
}

func run() error {
	token, err := loadToken()
	if err != nil {
		return err
	}
	channelID := defaultChannelID
	if c := strings.TrimSpace(os.Getenv("GIVEPIECE_CHANNEL_ID")); c != "" {
		channelID = c
	}

	s, err := discordgo.New("Bot " + token)
	if err != nil {
		return fmt.Errorf("create session: %w", err)
	}
	// MessageContent is a privileged intent: it must be switched on in the
	// Developer Portal (Bot tab -> Message Content Intent) or the gateway
	// rejects the connection.
	s.Identify.Intents = discordgo.IntentsGuilds | discordgo.IntentsGuildMessages | discordgo.IntentMessageContent

	b := &bot{channelID: channelID, http: &http.Client{Timeout: 60 * time.Second}}

	ready := make(chan *discordgo.Ready, 1)
	s.AddHandlerOnce(func(_ *discordgo.Session, r *discordgo.Ready) { ready <- r })
	s.AddHandler(b.onInteraction)
	s.AddHandler(b.onMessage)

	if err := s.Open(); err != nil {
		return fmt.Errorf("connect to Discord: %w\n(check the token, and enable \"Message Content Intent\" in the Developer Portal -> Bot)", err)
	}
	defer s.Close()

	var r *discordgo.Ready
	select {
	case r = <-ready:
	case <-time.After(30 * time.Second):
		return errors.New("timed out waiting for Discord READY (is Message Content Intent enabled in the Developer Portal?)")
	}
	log.Printf("logged in as %s#%s (%s)", r.User.Username, r.User.Discriminator, r.User.ID)

	ch, err := s.Channel(channelID)
	if err != nil {
		return fmt.Errorf("cannot access channel %s (is the bot in the server and can it see that channel?): %w", channelID, err)
	}
	if ch.GuildID == "" {
		return fmt.Errorf("channel %s is not a server channel", channelID)
	}
	b.guildID = ch.GuildID
	guildName := ch.GuildID
	if g, err := s.Guild(ch.GuildID); err == nil {
		guildName = g.Name
	}
	log.Printf("watching #%s in server %q (%s)", ch.Name, guildName, ch.GuildID)

	cmds := []*discordgo.ApplicationCommand{{
		Name:        "givepiece",
		Description: "DM the next message sent in this channel to a user",
		Options: []*discordgo.ApplicationCommandOption{{
			Type:        discordgo.ApplicationCommandOptionUser,
			Name:        "user",
			Description: "Who gets the pieces",
			Required:    true,
		}},
	}}
	// Guild-scoped command: shows up instantly (global commands can take up to an hour).
	if _, err := s.ApplicationCommandBulkOverwrite(r.User.ID, ch.GuildID, cmds); err != nil {
		return fmt.Errorf("register /givepiece (re-invite the bot with the applications.commands scope): %w", err)
	}
	log.Printf("/givepiece registered. Running - press Ctrl+C to stop.")

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, os.Interrupt, syscall.SIGTERM)
	<-stop
	log.Printf("shutting down")
	return nil
}

func (b *bot) onInteraction(s *discordgo.Session, i *discordgo.InteractionCreate) {
	if i.Type != discordgo.InteractionApplicationCommand {
		return
	}
	data := i.ApplicationCommandData()
	if data.Name != "givepiece" {
		return
	}

	reply := func(msg string, ephemeral bool) {
		resp := &discordgo.InteractionResponseData{
			Content:         msg,
			AllowedMentions: &discordgo.MessageAllowedMentions{}, // no pings in the channel
		}
		if ephemeral {
			resp.Flags = discordgo.MessageFlagsEphemeral
		}
		if err := s.InteractionRespond(i.Interaction, &discordgo.InteractionResponse{
			Type: discordgo.InteractionResponseChannelMessageWithSource,
			Data: resp,
		}); err != nil {
			log.Printf("interaction respond: %v", err)
		}
	}

	if i.ChannelID != b.channelID {
		reply(fmt.Sprintf("Use this in <#%s>.", b.channelID), true)
		return
	}
	if len(data.Options) == 0 {
		reply("Pick a user.", true)
		return
	}
	target := data.Options[0].UserValue(nil) // ID only; resolved user is in data.Resolved
	if data.Resolved != nil {
		if u, ok := data.Resolved.Users[target.ID]; ok {
			target = u
		}
	}
	if target.Bot {
		reply("Can't DM a bot.", true)
		return
	}

	invoker := ""
	if i.Member != nil && i.Member.User != nil {
		invoker = i.Member.User.ID
	} else if i.User != nil {
		invoker = i.User.ID
	}

	b.mu.Lock()
	prev := b.next
	b.next = &pending{targetID: target.ID, byID: invoker, armedAt: time.Now()}
	b.mu.Unlock()

	msg := fmt.Sprintf("Next message in this channel will be DMed to <@%s>.", target.ID)
	if prev != nil && prev.targetID != target.ID {
		msg += fmt.Sprintf(" (Replaced pending one for <@%s>.)", prev.targetID)
	}
	reply(msg, false)
	log.Printf("armed: next message -> %s (by %s)", target.ID, invoker)
}

func (b *bot) onMessage(s *discordgo.Session, m *discordgo.MessageCreate) {
	if m.ChannelID != b.channelID || m.Author == nil || m.Author.Bot {
		return
	}
	if m.Type != discordgo.MessageTypeDefault && m.Type != discordgo.MessageTypeReply {
		return // pins, joins, etc.
	}
	if strings.TrimSpace(m.Content) == "" && len(m.Attachments) == 0 {
		return // e.g. sticker-only; keep waiting for a real message
	}

	b.mu.Lock()
	p := b.next
	b.next = nil
	b.mu.Unlock()
	if p == nil {
		return
	}

	if err := b.deliver(s, p.targetID, m.Message); err != nil {
		log.Printf("deliver to %s failed: %v", p.targetID, err)
		_, _ = s.ChannelMessageSendComplex(m.ChannelID, &discordgo.MessageSend{
			Content:         fmt.Sprintf("Couldn't DM <@%s>: %v (their DMs may be closed). Run /givepiece again to retry.", p.targetID, err),
			Reference:       m.Reference(),
			AllowedMentions: &discordgo.MessageAllowedMentions{},
		})
		return
	}
	log.Printf("delivered message %s from %s to %s (%d attachment(s))", m.ID, m.Author.ID, p.targetID, len(m.Attachments))
	if err := s.MessageReactionAdd(m.ChannelID, m.ID, "✅"); err != nil {
		log.Printf("react: %v", err)
	}
}

type dlFile struct {
	name, contentType string
	data              []byte
}

func (b *bot) deliver(s *discordgo.Session, targetID string, m *discordgo.Message) error {
	dm, err := s.UserChannelCreate(targetID)
	if err != nil {
		return fmt.Errorf("open DM: %w", err)
	}

	text := fmt.Sprintf("here's ur pieces <@%s>", targetID)
	if c := strings.TrimSpace(m.Content); c != "" {
		text += "\n" + m.Content
	}

	// Re-upload attachments (Discord CDN links expire). Anything too big to
	// upload is sent as a link instead.
	var files []dlFile
	var links []string
	for _, a := range m.Attachments {
		if a.Size > maxUploadBytes {
			links = append(links, a.URL)
			continue
		}
		data, err := b.download(a.URL)
		if err != nil {
			log.Printf("download %s: %v (sending link instead)", a.Filename, err)
			links = append(links, a.URL)
			continue
		}
		files = append(files, dlFile{name: a.Filename, contentType: a.ContentType, data: data})
	}
	if len(links) > 0 {
		text += "\n" + strings.Join(links, "\n")
	}

	mentions := &discordgo.MessageAllowedMentions{Users: []string{targetID}}
	chunks := splitText(text, maxMessageLength)
	batches := batchFiles(files)

	// Text chunks first; the first file batch rides on the last text chunk.
	for idx, chunk := range chunks {
		msg := &discordgo.MessageSend{Content: chunk, AllowedMentions: mentions}
		if idx == len(chunks)-1 && len(batches) > 0 {
			msg.Files = toDiscordFiles(batches[0])
			batches = batches[1:]
		}
		if _, err := s.ChannelMessageSendComplex(dm.ID, msg); err != nil {
			return fmt.Errorf("send DM: %w", err)
		}
	}
	for _, batch := range batches {
		if _, err := s.ChannelMessageSendComplex(dm.ID, &discordgo.MessageSend{Files: toDiscordFiles(batch)}); err != nil {
			return fmt.Errorf("send DM file: %w", err)
		}
	}
	return nil
}

func (b *bot) download(url string) ([]byte, error) {
	resp, err := b.http.Get(url)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, maxUploadBytes+1))
	if err != nil {
		return nil, err
	}
	if len(data) > maxUploadBytes {
		return nil, errors.New("file larger than upload limit")
	}
	return data, nil
}

// batchFiles groups files so each message stays within the upload size and
// file-count limits.
func batchFiles(files []dlFile) [][]dlFile {
	var out [][]dlFile
	var cur []dlFile
	size := 0
	for _, f := range files {
		if len(cur) > 0 && (len(cur) == maxFilesPerMsg || size+len(f.data) > maxUploadBytes) {
			out = append(out, cur)
			cur, size = nil, 0
		}
		cur = append(cur, f)
		size += len(f.data)
	}
	if len(cur) > 0 {
		out = append(out, cur)
	}
	return out
}

func toDiscordFiles(fs []dlFile) []*discordgo.File {
	out := make([]*discordgo.File, 0, len(fs))
	for _, f := range fs {
		out = append(out, &discordgo.File{Name: f.name, ContentType: f.contentType, Reader: bytes.NewReader(f.data)})
	}
	return out
}

// splitText splits s into chunks of at most limit runes, preferring newlines.
func splitText(s string, limit int) []string {
	var out []string
	for utf8.RuneCountInString(s) > limit {
		r := []rune(s)
		cut := limit
		if nl := strings.LastIndex(string(r[:limit]), "\n"); nl > 0 {
			cut = utf8.RuneCountInString(string(r[:limit])[:nl])
		}
		out = append(out, string(r[:cut]))
		s = strings.TrimLeft(string(r[cut:]), "\n")
	}
	if s != "" {
		out = append(out, s)
	}
	return out
}
