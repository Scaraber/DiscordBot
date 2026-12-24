# Run the bot on Oracle's free server

About 20 minutes, once. Afterwards everything is a `server` command on your PC.

## What you get

A small Arm server in Oracle's Always Free allowance, set up like this:

- **Closed to the internet.** The only open port is SSH, and only for your home address. Nobody else gets an answer.
- **SSH keys only.** No passwords, no root login. The connection can carry the admin page and nothing else.
- **The bot is boxed in.** It runs as its own user without any privileges, cannot change its own code, and cannot
  see the rest of the server or Oracle's control interface.
- **The admin page is private.** It runs only while you have it open, inside the SSH connection.
- **It looks after itself.** Ubuntu security updates install automatically (restarts at 04:30 server time when
  needed), the bot restarts after crashes, and logs are deleted after 14 days.
- **Backups.** The bot's data nightly, 14 copies, on the server. The whole disk weekly, kept three weeks by Oracle,
  within the five free backups.

## Set it up

1. **Make the SSH key.** In the bot's folder on your PC run `.\server new-key`, choose a passphrase, and keep the line
   it prints.
2. **Create an [Oracle Cloud account](https://www.oracle.com/cloud/free/).** The card is only an identity check. Pick
   your home region with care: free servers exist only there and it cannot be changed. Turn on two-step sign-in.
   Stay on the free account; do not choose "Upgrade".
3. **Create the server.** In the Oracle console open Developer Services > Resource Manager > Stacks > Create stack.
   Choose *My configuration*, then *Folder*, and add this `deploy/oracle` folder. On the next page paste the key line and
   [your home IPv4 address](https://checkip.amazonaws.com). Then tick *Run apply* and create it.
4. **Connect.** When the job has succeeded, copy `server_ip` from its Outputs, wait five minutes for the first start,
   and run `.\server connect ADDRESS`. The first time, SSH shows a fingerprint. To be certain it is your server, compare
   it with the one in Oracle's console history (the instance's page > Console connection).
5. **Send your keys.** Run `.\server keys`. It sends your `.env` through SSH and starts the bot. If you
   keep your keys in the admin app instead, run `.\server admin`, open the link it prints, and enter them there: keys saved on
   your PC are locked to that PC and cannot be copied. Stop the bot on your PC
   first, or both will answer.

Run `.\server` for the other commands: status, logs, admin, update, backup and restore.

## When something is in the way

- **"Out of host capacity" in step 3.** The free Arm servers in your region are taken right now. Edit the stack, set
  another availability domain (2 or 3), and apply again, or try again later.
- **SSH stops connecting.** Your home address probably changed. Edit the stack, enter the new address, and apply. The
  server and its data stay as they are.
- **Oracle takes the server back.** Oracle may reclaim free Arm servers that stay under 20% of processor, network *and*
  memory for seven days. The server is sized so that the bot normally uses more than 20% of its memory, but that is not a
  guarantee. Run `.\server backup` now and then to keep a copy on your PC. After a new server is up, use
  `.\server keys` and `.\server restore FILE`.
- **An update does not run.** `.\server update` goes back to the previous version by itself.
- **Do not destroy the stack** unless you want the server and its data gone.

Data backups never contain keys or chat history, so chats you delete do not live on in them. Keys saved on the admin page are encrypted, and the secret that opens them,
`/etc/discord-bot/master.key`, never leaves the server; on a new server enter the keys again. Oracle's weekly disk backups contain both, as they copy the whole disk.

## Another server

`deploy/server/install.sh` works on any Ubuntu 24.04 machine with this repository in `/opt/discordbot`. The firewall is
then up to you: allow SSH from your own address only.
