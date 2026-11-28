# Sources of the memory of communications

The collection of communications (FTR.NAB.CMN-0003) reads a source through its MCP server in the catalog.
An item of the catalog becomes a source in **Admin → Memory of communications → Sources**: choose the
adapter of its server and mark it. Only a personal item with an adapter can be a source.

| Adapter | Server | Sources |
| --- | --- | --- |
| `gmail` | The official Gmail MCP of Google | Gmail |
| `mail` | `imap-mcp` of the stand (any mail with OAuth for IMAP) | The mailbox, named by the item |
| `vkworkspace` | The official MCP of VK WorkSpace, `https://ai.workspace.vk.ru/mcp` | VK Teams, VK WorkMail |

## VK WorkSpace (FTR.NAB.ADM-0001)

1. **Admin → Catalog → Add MCP**: URL `https://ai.workspace.vk.ru/mcp`, access **personal**, personal access
   **OAuth MCP (automatic)**. On save Nabu finds the authorization server of VK WorkSpace and registers its client
   with the callback of MCP items, `https://<PUBLIC_API_URL>/api/v1/oauth/mcp/callback`; the card shows the server
   and the client. Nothing is entered by hand.
   That one address is shared by every MCP item, so it must be in the allowlist of the VK WorkSpace deployment:
   VK accepts only a loopback address, the callback of the Claude app and the addresses its deployment lists, and
   answers `invalid_request: redirect_uri is missing or is not one of…` to any other. Ask VK support to add the
   address; until then **Connect** cannot pass and the item stays unusable.
2. Connect the item yourself in **Connections** and press **Check** in the card: the tools of the server appear.
   Allow the tools the agent may use; the collection needs `messenger-get-current-user`,
   `messenger-list-chats`, `messenger-list-messages` for VK Teams and `mail-list-folders`, `mail-search`,
   `mail-read-thread` for the mail. A source whose tools are not allowed is not offered to users.
3. **Admin → Memory of communications → Sources**: adapter `vkworkspace`, mark it as a source.
4. Users connect VK WorkSpace in **Connections** and switch on «VK Teams» and «VK WorkMail» in the
   settings of the collection.

What is collected:

- VK Teams: private chats and groups. A day of a group gets a note only when the user wrote or was mentioned;
  channels, chats with bots and muted groups are skipped — a user returns a muted group in the settings of the
  collection. The discussions of a day join the note of its chat. A run reads at most `MEMORY_VK_CHAT_LIMIT`
  messages of a chat.
- VK WorkMail: the own folders without spam, drafts and trash; newsletters and shared mailboxes are skipped.
- Reading marks nothing as read; the collector gets only the read tools.

**Re-register the client** in the card when VK WorkSpace forgot it: the connections of users are reset, they
connect again, and their collection pauses until then. If the discovery fails, the card names the reason
and offers to fill OAuth in by hand. Re-register once after an upgrade from a version that registered the
client with the per-item address (`…/api/v1/oauth/callback/<item id>`): VK WorkSpace ignores the mismatch,
but another MCP server remembers the address it was given and would refuse the exchange of the code.

## Meetings (FTR.NAB.MEM-0003)

A user uploads a recording of a meeting (up to 2 hours, 500 MB) in «Memory → Communications». The
audio lives in the personal space (`meetings/<id>/recording.<ext>`) until the note is deleted; the
transcript is temporary — it is removed when the summary is ready and survives a failure for 24
hours. The batch lane of `nabu-asr` transcribes it, the model of the memory writes the summary and
proposes commitments; the user confirms who owes what before anything is saved. The note is a
record of the memory with the level «Meeting»: it is searched, filtered by the source «Meetings»
and removed by the same retention as the other records.

## Commitments of subordinates (FTR.NAB.MEM-0002)

In «Memory → Collection» the user may choose up to 20 people with an email. The collector saves the
promises of those people with the direction `subordinate` («Должны подчинённые»), visible as a
fourth segment in «Memory → Commitments» and as a separate block of the daily and weekly digests.
The setting applies to the next collection: past commitments are not reclassified. The toggle in
the chat only filters the list and never changes the collection.
