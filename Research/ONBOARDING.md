# Berean setup

Ask ChatGPT to “Open Berean Study preferences” or choose **Set up** on a passage. Choose a study focus and translation. Expand **Optional resources** to change group priorities or individual commentaries. Choose **Save preferences** or **Later**. Reopen **Preferences** from any study or **Sources → Study preferences** below the passage.

Primary and Secondary guide ChatGPT's ranking. On request limits automatic retrieval when ChatGPT passes requested=false. Excluded blocks new research results for that source even on direct requests. An individual commentary cannot bypass a group restriction. Old messages remain visible.

The Render service uses a dedicated Postgres database for encrypted reader preferences and expiring OAuth records. Keep BEREAN_DATABASE_URL, BEREAN_REGISTRATION and each reader's BEREAN_ACCESS key stable across deployments. Set these only in the service environment. Losing the registration secret prevents reading existing records. Reconnect with your invited email after a session expires. A database error stops the lookup so excluded sources cannot silently return. Offline installations continue using local files.

The MCP uses the official Emmaus packs-v3 core, with additional translations pinned separately to packs-v2. A scheduled GitHub check compares upstream releases and digests without changing the live library. Keep the pinned data under review separately from the Swift application.

## Cross-reference exception

The packs-v3 importer writes the zero-based destination book index as the starting verse. Its Luke 4:4 rows point to Deuteronomy 8:4 and Matthew 4:39. The installer therefore extracts just the cross-reference table from the checksum-verified packs-v2 asset, retaining original row IDs. Both retrieval and citation verification use that separate index and credit packs-v2. Revisit this exception when upstream fixes the importer and republishes its database. Keep the original Mac build pinned pending a corresponding native fix.


## Private invitation settings for the host

Enable email sign-up and sign-in with verification codes in Neon Auth. Trust the exact HTTPS origin of your Berean server. In the server environment, set BEREAN_AUTH_URL to the branch Auth URL and BEREAN_EMAIL_INVITES to a JSON object such as `{"owner@example.org":"legacy","reader@example.org":"reader-0002"}`. Never commit the real invite list.

Use legacy only for the verified owner of the original single-key profile. Keep that single BEREAN_ACCESS value stable as its internal identity seed. When the invite map is configured, key login and old key-authenticated sessions are disabled. Without the map, the prior key deployment remains in compatibility mode. Never remove the map to revoke a reader. Instead remove just their entry and redeploy. Use a unique, permanent ID for each additional person. Never reassign an ID. The map gates Berean independently of Neon account creation.

For this pilot, verification uses Neon's shared sender. Configure a dedicated email provider before expanding beyond development testing.
