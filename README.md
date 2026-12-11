# Store to sheet order sync

Every new order in an online store (Shopify) is added by itself to a sales sheet
(Google Sheets).

![A customer buys, and the order shows up in the sheet](video/preview.png)

- **The sheet is down?** Orders wait in line, saved to disk, and are tried again.
- **The server restarts?** The line is still there.
- **The store sends the same order twice?** It goes in once.
- **A row was written but the answer got lost?** It looks in the sheet before trying again.
- **Something needs fixing?** A status page shows it in plain words, with a "Try again" button.

See it in action: [video/demo.mp4](video/demo.mp4)

## Try it

You need [Docker](https://docs.docker.com/get-docker/). No accounts, no keys.

1. `docker compose up --build`
2. Open <http://localhost:8102/controls>. It has links to three pages: a store where
   you can buy something, the sales sheet and the owner's status page.
3. Place an order and watch it reach the sheet. Then, on the first page, turn the
   sheet off, place three more, and turn it back on.

The store, Ollenby, is made up. So are its customers.

`docker compose down -v` clears everything.

## Choose the columns

[sync.toml](sync.toml) says which field goes to which column:

```toml
"Customer" = "{customer.first_name} {customer.last_name}"
"Total"    = { number = "{total_price}" }
```

Edit it and run `docker compose restart`.

## Use it for real

You need a server with Docker and a domain pointing to it.

1. `cp .env.example .env` and fill it in: it explains where each thing is.
2. `docker compose -f compose.live.yaml up -d --build`. It gets its own HTTPS certificate.
3. In Shopify, create a webhook for "Order creation", in JSON, to `https://YOUR-DOMAIN/webhooks/shopify`.

To try only the sheet, fill in `GOOGLE_SHEET_ID` and the key file, and start the
demo: the made-up store will write to your real sheet.

## How it is built

Python with FastAPI and SQLite.

| File | What it does |
|---|---|
| `order_sync/shopify.py` | Checks the signature of each notification |
| `order_sync/app.py` | Receives the notifications and shows the status page |
| `order_sync/queue.py` | The waiting line, on disk |
| `order_sync/worker.py` | Delivers the orders, oldest first |
| `order_sync/sheets.py` | Writes to Google Sheets |
| `demo/` | The made-up store and the local sheet |
| `video/make.mjs` | Films the demo: says how at the top |

To connect other programs, replace `shopify.py` or `sheets.py`.

## Good to know

- It copies **new** orders, one way. Later edits and cancellations are not copied.
- The sheet's "Order ID" column is how it knows what is already there: do not edit it.
- Shopify keeps retrying for about 4 hours if this server is off. After that, the order has to be added by hand.
- After a lost answer it waits 200 seconds before looking, because Google can take up to 180 to finish writing.

## Tests

`uv run pytest`

They cover signatures, duplicates, outages, restarts, lost answers and the columns.
The Google Sheets code runs against simulated answers, not a real account.

The photos are from Unsplash: see [CREDITS.md](CREDITS.md).
