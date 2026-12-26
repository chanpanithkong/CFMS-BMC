# CFMS-BMC Front Office

The app the staff use on a tablet or phone: tables, orders, the kitchen queue, payments and the cash drawer. It uses the same accounts, permissions and data as the back office, in English and Khmer.

Open it at **http://localhost:8081/frontoffice** once `docker compose up -d --build` has run. On a tablet, use the `https://` address that `ops/setup.ps1` shows instead of `localhost`, and "Add to home screen" to open it like an app.

## Who sees what

The screens follow the permissions of the account.

| Role | Screens |
|---|---|
| Server | Tables, Order, Kitchen (view and serve) |
| Cashier | Tables, Order, Kitchen (view and serve), payments, cash drawer |
| Barista, kitchen | Kitchen |
| Kitchen and recipe manager | Kitchen (view) |
| Supervisor | Orders in progress, Kitchen (view), confirming payments, drawer differences |
| Administrator | Everything |
| Other roles | A link to the back office |

## PIN sign-in on a shared tablet

1. Sign in once with your password.
2. Open the menu under your letter (top right) and choose **Set my PIN**. The PIN has 4 digits.
3. From then on, tap **Switch person** (or wait for the idle lock), tap your name and type the PIN. The person before is signed out in the same step.

- The PIN works only on a device where you have used your password. On another tablet, sign in there once with the password.
- After 5 wrong PINs, the PIN is off until you use your password. The password itself stays usable.
- A new password or a suspended account takes your name off every device.
- Administrators, finance officers and people with two-factor sign-in have no PIN (SEC-09).
- PINs are stored with the `JWT_SECRET_KEY` mixed in. After you change that key, everybody sets the PIN again.

## How an order runs

- **Dine in:** seat the guests, add items, send to the kitchen, serve, take payment.
- **Takeaway:** add items, take payment. The order then goes to the kitchen by itself.

Items are saved on the server as soon as they are tapped, so another tablet sees them at once.

- **Cash** needs an open drawer in that currency.
- **KHQR** stays pending until the bank confirms it, or a supervisor does with the bank reference.

## Floor map

The Tables screen shows each area from above, with every table in the colour of its stage. **Map / List** switches to the cards; each device remembers its choice, and phones start with the list.

Servers and administrators tap **Arrange** above an area, drag the tables to where they really stand, choose a shape (square, round, long) and save. All devices then show the new map.

- Until an area is arranged, its tables stand in rows. A table added later in the back office takes the first free spot.
- With a keyboard, the arrow keys move the chosen table.

## Customer screen

A second display at the counter shows guests their items, the total in dollars and riel, how to pay, and their change. Texts are in Khmer and English together.

On the till, open the menu under your letter and choose **Customer screen**.

- **Another tablet:** open `/frontoffice/customer` on it and type the code from the till. It needs no sign-in and cannot open anything else. Set the tablet itself to never sleep.
- **A second monitor on the same computer:** choose **Open window**, move the window to the other monitor and make it full screen.

The link belongs to this till (this browser) and stays after a restart. The screen shows the order that is open on the Order screen or in the payment window. It never shows guest names, phone numbers or notes. When the till is locked, closed or silent for a minute, the order goes away.

**KHQR:** an administrator uploads the picture of the café's own KHQR code in the same window. Guests scan it and type the amount themselves, because no bank is connected yet; the payment is confirmed as before. Old pictures stay stored, and every change is in the audit log.

## Photos

The menu manager adds them in the back office: **Menu Items**, then the picture box at the start of the row. JPG, PNG and WebP work, up to 15 MB. The server cuts each one to the same shape (4:3, the middle part) and makes it small, so the tablet stays fast.

- As soon as one item has a photo, all tiles get room for one. Without any photo the tiles stay low.
- Pictures can be opened without a sign-in by their long random name, like a printed menu. Do not use them for anything private.
- They are kept in the `backend_storage` and `minio_data` volumes. The database backup does not contain them.

## Sold out

Tap **Sold out** on the order or kitchen screen, then tap what ran out. Servers, cashiers, the stations and supervisors may do this.

- It counts for this outlet only. All its tablets stop selling the item within about 5 seconds, and so do the back office order screen and partner delivery orders.
- **Only today** comes back by itself at the start of the next trading day. **Until I switch it on** stays.
- One size can be sold out while the others stay on sale. A meal deal is sold out while one of its parts is.
- Items already on an order stay there, with a red note until they are sent.
- To stop an item at every outlet, the menu manager switches its size off in the back office.

## Working on it

```powershell
npm install
$env:API_ORIGIN = "http://localhost:8081"
npm run dev
```

Then open http://localhost:3001. `npm run lint` checks the types and that every phrase has Khmer text in `src/lib/km.ts`.

| Folder | Contents |
|---|---|
| `src/app` | The page that signs in, reads the board every 5 seconds and shows the screens |
| `src/components` | Tables, order, kitchen, payment and drawer screens |
| `src/lib` | Connection to the backend, session, language, themes, order rules |
