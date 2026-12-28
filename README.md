# Clinic WhatsApp system (version 1)

Hosted on Vercel (app) and Supabase (Postgres and scheduled jobs).

## Deploy
1. Run `supabase/migrations/001_schema.sql` on your Supabase project.
2. Import this repository into Vercel and add the variables from `.env.example`.
3. Run `supabase/schedule.sql` with your app URL and CRON_SECRET filled in.

Staff page: /staff (any username, your STAFF_PASSWORD).

## Run locally
    pip install -r requirements.txt
    cp .env.example .env    # then fill it in
    uvicorn app:app --port 8000

## Connect WhatsApp
1. At developers.facebook.com create a Business app and add WhatsApp.
2. Copy the access token, phone number ID, app secret and the API version shown in the sample request (like vNN.0) into .env. The first token is temporary; create a permanent system user token before going live.
3. Use your Vercel address (HTTPS is built in).
4. Set the webhook to https://YOUR-DOMAIN/webhook with your VERIFY_TOKEN and subscribe to "messages".
5. Create a Utility template named appointment_reminder, language English (en):
   "Hello {{1}}, this is a reminder of your appointment on {{2}} with {{3}}. Send Hi to view or cancel it."
6. Add a payment method and send "Hi" to the number.

For the daily report with Gmail, use an app password as SMTP_PASS.

Back up the Supabase database regularly. It holds patient data.
