# Historical follow-ups

A normal study opens on the passage. No new panel, search or signup is needed.
A reader can ask “How did Matthew Henry understand this?” Berean uses the
installed Emmaus commentary and cites its actual verse range. For example,
Henry's entry 64943 covers Luke 4:1–13, even if the question concerns verse 3.

In Sermon preparation, the host may offer one relevant follow-up if the study
doesn't already contain commentary. The host can omit the question. The
suggestion leaves the author open unless the reader names one. It is an invitation to check a source, never an assertion that it exists.
A reader who has excluded commentary gets no such suggestion. Existing choices
to automatically include specific Emmaus commentaries still apply.

## Optional Christian Open Library connection

The hosted integration is disabled by default. The pilot does not share a
personal login. See https://github.com/Christian-open-library/Connector for
the provider's terms. Ask hello@christianopenlibrary.org for a written license
and an application link. Suggested inquiry, not sent:

> We're piloting Berean, a free, invitation-only Bible study tool in ChatGPT.
> Could we license an app link for on-demand verse citations and one supporting
> passage per request? Readers would see attribution and original source links.
> We would not mirror or index your books. What pricing, usage limits and
> citation requirements apply? Could you provide a test link and sample
> find_scripture_citations and read_passage responses?

After written approval, set BEREAN_COL_LICENSED_URL in the staging server's
secret settings and restart. Use only the issued HTTPS application URL on
mcp.christianopenlibrary.org. Never put it in Git, a chat or a user profile.
Refresh Berean's tools and start a fresh chat. The server registers
historical_citations only with a configured link. A reader's independent
ChatGPT connection is separate. The server cannot borrow its credentials.

Verify the live schema and IDs against the provider before production.
From Research run python3 -m unittest test_historical and then check in staging:

1. Study Luke 4:3. Confirm zero calls to the external library.
2. Ask whether Spurgeon cited the verse. Confirm the exact English reference
   and author are the only search inputs apart from a result limit. For Psalms,
   first confirm English numbering. A supported passage ID permits one context read.
3. Check the author's own words, title, page and scan. A publication year is
   insufficient evidence for a preaching date. Index hits alone are leads.
4. Verify no match and service failure give different answers. Check an excluded
   commentary profile and a second reader. No external records go into exports.
5. Remove the secret, restart and refresh tools to disable the connection.

Tests use a simulated MCP server. Supported filters are defined in historical.py.
No raw search prompts, conversation text, Berean account tokens or notes are sent.
