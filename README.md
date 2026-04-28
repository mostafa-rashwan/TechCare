# TechCare

A website and REST API for booking a doctor or a nurse who comes to your home in Egypt. People can also order medicines from a pharmacy and find a blood donor. It is a university project built with Django, with a Flutter app that uses the same API.

**[Try the demo](https://mostafarashwan.pythonanywhere.com)**: choose a role on the Log in page. It needs no account, and its people and money are invented.

![The home page: a doctor measures a woman's blood pressure on her sofa, and a search for a doctor, a nurse, medicines or blood](docs/home.png)

## What each person can do

| Role | On the site |
| --- | --- |
| Patient or donor | Search doctors and nurses by governorate, book a free time, order medicines, confirm and rate |
| Doctor | Set a price and working hours, then accept, reject or suggest another time |
| Nurse | The same, with a list of services and prices |
| Pharmacist | Manage medicines and stock, and follow each order until it is delivered |
| Donor | See requests that match their blood type and governorate, and offer to donate |
| Admin | Check documents, approve or block accounts, and settle visits that one side never confirmed |

Anyone with an account can ask for blood.

| Booking a nurse | Ordering medicines |
| --- | --- |
| ![Choosing services, a day and a time](docs/booking.png) | ![Choosing medicines, with the delivery form and the total](docs/pharmacy.png) |

## How a booking and its payment work

1. The price is held from the patient's wallet when they ask for a visit.
2. If the provider rejects, the patient cancels in time, or nobody answers before the visit, the money goes back.
3. When both sides confirm that the visit happened, the provider is paid the price minus a 15% TechCare fee.

Medicine orders work the same way, and rejected orders also return the stock.

**The wallet holds test money.** No bank or payment company is connected.

A doctor or nurse appears in the search after an admin approves them, and only while they have working hours, a price, and at least 20% of that price in their wallet.

## Run it

You need Python 3.12 or newer.

```bash
python -m venv venv
venv\Scripts\activate          # on macOS or Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env         # on macOS or Linux: cp .env.example .env
python manage.py migrate
python manage.py demo_data
python manage.py runserver
```

Put your own `SECRET_KEY` in `.env`; the file shows how to create one. Then open <http://localhost:8000>.

`demo_data` adds invented people. All of them have the password `Demo-pass1`:

| User name | Role |
| --- | --- |
| `mariam` | Patient |
| `omar` | Donor |
| `youssef`, `salma`, `hany` | Doctors |
| `huda`, `karim` | Nurses |
| `nour` | Pharmacist |
| `admin` | Admin, at `/admin/` |

Logging in needs a six-digit code. Without email settings in `.env`, the code is printed in the terminal.

## Put a demo online

With `DEMO=true`, visitors enter with a button for each role, so the site needs no passwords and sends no emails. It has no admin account, ignores uploaded files, and starts again with fresh data every day.

These are the steps on a free [PythonAnywhere](https://www.pythonanywhere.com) account. In a Bash console:

```bash
git clone --depth 1 https://github.com/mostafa-rashwan/TechCare.git
python3.13 -m venv venv
venv/bin/pip install --no-cache-dir -r TechCare/requirements.txt
cd TechCare
cp .env.example .env     # then edit it, see below
../venv/bin/python manage.py migrate
../venv/bin/python manage.py collectstatic --no-input
```

In `.env`, set your own `SECRET_KEY`, `DEBUG=false`, `DEMO=true`, `HTTPS=true` and `ALLOWED_HOSTS=<your user name>.pythonanywhere.com`. On the Web page, add a web app with manual configuration for Python 3.13, choose the `venv` folder, and make its WSGI file import `application` from `project.wsgi`.

## Tests

```bash
python manage.py test
```

They cover the booking, payment, order and donation rules, and check that one user cannot open or change what belongs to another.

## Where things are

| Folder | What is in it |
| --- | --- |
| `accounts` | Sign-up, one-time codes, profiles, uploaded documents |
| `bookings` | The rules and pages for visits. `services.py` is the best place to start reading |
| `doctor`, `nurse` | The tables for each kind of visit |
| `pharmacy` | Medicines and orders |
| `donor` | Blood requests and offers |
| `wallet` | Balances, held payments, ledger, notifications |
| `api` | JSON endpoints for the app. They call the same rules as the pages |
| `flutter_section` | The mobile app |
| `UI`, `Front-end Templates` | The team's first designs and static pages |

The API documentation is at `/wallet/api/docs/` while the server runs.

## Limits

- In the mobile app, every donor screen still shows sample data. So do the wallet, blood donation, complaints and notifications screens of the other roles, and there are no pharmacy screens. The API already has blood donation, the donor profile and ordering medicines; the app does not call them yet.
- Pharmacists manage medicines and orders on the website only.
- Requests that nobody answered are closed when someone opens a list, not by a background job.
- SQLite is enough for a demonstration. A real launch would need another database, a payment provider and a legal review.

## Photos and font

The picture on the home page and the doctor with the phone were supplied by the project owner. The other photos are free to use under the [Unsplash license](https://unsplash.com/license), and some of them were recoloured or cut out. They are by [@mreke88](https://unsplash.com/@mreke88), [@nappystudio](https://unsplash.com/@nappystudio), [@tamanna_rumee](https://unsplash.com/@tamanna_rumee), [@adhityaaztvn](https://unsplash.com/@adhityaaztvn), [@etactics](https://unsplash.com/@etactics), [@rhsupplies](https://unsplash.com/@rhsupplies), [@jor0e](https://unsplash.com/@jor0e), [@halacious](https://unsplash.com/@halacious) and [@enginakyurt](https://unsplash.com/@enginakyurt). No picture shows the invented people in the demo. The font is [Figtree](https://github.com/erikdkennedy/figtree), under the Open Font License in `static/fonts`.

## Team

- **Mostafa Mohamed Rashwan**: Django back end, API, website
- **Farouk Ahmed**: Flutter app, part of the API, design and static pages
- **Mostafa Elsharawy**: static pages, part of the Flutter app
- **Desha**: part of the accounts and API code

The app and the static pages were built from February to May 2026, next to the first version of the back end. The back end was rewritten in December 2026. This repository starts with that rewrite, and adds the app and the static pages as they were.
