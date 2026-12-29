# HelpDesk

## Setup (Python 3.10+, PostgreSQL)
    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env               # Windows: copy .env.example .env

Create the database (in `psql` as the postgres user):

    CREATE USER helpdesk WITH PASSWORD 'helpdesk' CREATEDB;
    CREATE DATABASE helpdesk OWNER helpdesk;

Then:

    python manage.py migrate
    python manage.py createsuperuser
    python manage.py runserver
    python manage.py test

## Roles
| Role | How to grant | Can do |
|---|---|---|
| User | Registers | Create and view own tickets, reply, edit while Open, close and reopen |
| Staff | Admin > Users > "Staff status" | See all tickets, assign, set status and priority |
| Admin | createsuperuser | Everything, plus manage users and delete records |

## Structure
`config/` settings, `accounts/` authentication, `tickets/` models, views and forms, `templates/`, `static/`.

For production: set DEBUG=False and a strong SECRET_KEY, serve over HTTPS, run a WSGI server, and serve static files after `collectstatic`.
