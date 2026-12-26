# CFMS-BMC Front Office

The app the staff use on a tablet or phone: tables, orders, the kitchen queue, payments and the cash drawer. It uses the same accounts, permissions and data as the back office, in English and Khmer.

Open it at **http://localhost:8081/frontoffice** once `docker compose up -d --build` has run. On a tablet, use the address of the computer instead of `localhost`, and "Add to home screen" to open it like an app.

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

## How an order runs

- **Dine in:** seat the guests, add items, send to the kitchen, serve, take payment.
- **Takeaway:** add items, take payment. The order then goes to the kitchen by itself.

Items are saved on the server as soon as they are tapped, so another tablet sees them at once.

- **Cash** needs an open drawer in that currency.
- **KHQR** stays pending until the bank confirms it, or a supervisor does with the bank reference.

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
