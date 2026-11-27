# TraceBite – functional testing checklist

Tick each box while you click through the application (about 30 minutes). Start from a fresh demo database:
`python database\db.py --reset` (type YES), then `python app.py`. Log in as **manager** unless a step says otherwise.
Automated tests: `python -m unittest discover -s tests -t .` (should end with `OK`).

## A. The 16-step workflow from the project brief

- [ ] 1. **Suppliers → Add supplier** “Test Mills”. It appears in the list at once (no page reload).
- [ ] 2. **Inventory → Add material** “Test Flour” (kg, minimum 50, supplier Test Mills) and “Test Sugar”. Both show the supplier.
- [ ] 3. **Receive stock**: use the **+** button: 300 kg flour, 120 kg sugar, note “Invoice 1001”. In-stock values update; **Stock history** shows two receipts.
- [ ] 4. **Customers → Add customer** “Test Cafe” with phone and e-mail.
- [ ] 5. **Orders → New order**: customer Test Cafe, delivery date, product “Test Cookies” 100 × 90. The total shows 9,000. Click **Confirm order**.
- [ ] 6. On the order page click **New batch** → create it (order and product line preselected). A batch code `BATCH-year-nnn` appears.
- [ ] 7. On the batch page: **Start production**, then **Record / edit materials**: 60 kg flour, 25 kg sugar → Save.
- [ ] 8. **Inventory** now shows flour 240, sugar 95. Open **Record / edit materials** again and Save without changes: stock does **not** change again.
- [ ] 9. **Record inspection** (Moisture content, expected ≤ 5 %, observed 6.1 %, Fail): the form asks for a corrective action. Save it. **Approve quality** is disabled.
- [ ] 10. Record a passing re-test (4.2 %) and a Net weight Pass. **Approve quality** becomes available – click it. The batch shows *Approved*.
- [ ] 11. **Complete production** with 102 produced. The order status becomes *Completed* by itself.
- [ ] 12. **Invoices → Generate invoice** for the order. Preview shows subtotal, tax and total. The invoice page prints cleanly (Print button).
- [ ] 13. **Record payment** 4,000 (Bank Transfer, reference). Invoice status = *Partially Paid*. Try paying more than the balance: it is refused.
- [ ] 14. **Dispatch → New dispatch**: quantity above 100 is refused; 100 is accepted (Ready). **Update status** → Dispatched (transporter required) → Delivered. The order becomes *Dispatched*, then *Delivered*.
- [ ] 15. Pay the remaining balance. Invoice status = *Paid*; **Payments → Outstanding invoices** no longer lists it.
- [ ] 16. **Reports & Audit → Trace** the order: customer, batch, materials, supplier, inspections (including the failed one and its corrective action), invoice, dispatch, payments, order history and activity log are all shown. Print preview looks clean.

## B. Manual SQL (VS Code)

Open `database/tracebite.db` with the SQLite extension, then run `PRAGMA foreign_keys = ON;` first.

- [ ] SELECT: run examples A1–A9 from `database/sql_examples.sql`; the results match what the website shows.
- [ ] INSERT a customer (B1). Refresh **Customers** (F5): it is listed and searchable.
- [ ] UPDATE its phone (C1). Refresh: the new phone is shown. Edit it on the website, then SELECT it: the website change is visible in SQL.
- [ ] DELETE it (D3). Refresh: it is gone.
- [ ] Try the “EXPECT ERROR” examples (F1–F6): the database refuses every one.
- [ ] CREATE/ALTER (E1–E5) run without breaking the website.
- [ ] After manual edits run `python database\verify_database.py` → *All checks passed*. Change a stock quantity by hand without a history row → the script reports it.
- [ ] Stop and restart the app: your manual data is still there (nothing is overwritten).

## C. Validation and safety

- [ ] Required fields, invalid phone/e-mail, negative quantity, impossible date (31 Feb), delivery date before order date are all refused with a clear message next to the field.
- [ ] Duplicate customer / supplier / material name is refused.
- [ ] Deleting a customer with orders, a supplier with materials, a material used in production, a started batch is refused with a reason.
- [ ] Every delete asks for confirmation first.
- [ ] Consuming more stock than available is refused and nothing changes.
- [ ] A dispatch above the produced or ordered quantity is refused; an unapproved batch cannot be dispatched.
- [ ] A payment above the balance, or with more than 2 decimals, is refused.

## D. Roles and sessions

- [ ] **operator**: can record production/inventory/dispatch; cannot add customers or create invoices; no audit log.
- [ ] **inspector**: can record inspections and approve; cannot change production or inventory.
- [ ] **admin**: Settings → Users (add/disable user, reset password) and *Back up now* work; you cannot disable yourself or the last admin.
- [ ] Logging out and opening a page redirects to the login page. Wrong password shows an error.

## E. Interface

- [ ] Light and dark theme: the toggle works and the choice is remembered after a reload; charts redraw in the new theme.
- [ ] All 12 sidebar pages open; the active page is highlighted. On a narrow window the menu opens with the ☰ button.
- [ ] Dashboard numbers change after you add an order, receive stock or record a payment (press Refresh).
- [ ] Low-stock alert appears in the bell after stock drops below the minimum and disappears after restocking.
- [ ] Reports: every report opens; date filters work; **Export CSV** downloads; **Print** shows no sidebar or buttons.
- [ ] Audit log: filters (user, action, record type, date, text) and paging work; entries link to existing records only.
