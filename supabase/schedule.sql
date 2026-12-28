-- Run once after deploying. Replace APP_URL and CRON_SECRET; do not commit the real secret.
create extension if not exists pg_cron;
create extension if not exists pg_net;
select cron.schedule('clinic-reminders', '*/5 * * * *', $$
  select net.http_post(url := 'APP_URL/jobs/reminders',
    headers := '{"Authorization": "Bearer CRON_SECRET"}'::jsonb, timeout_milliseconds := 30000) $$);
-- 15:30 UTC = 9:00 pm IST
select cron.schedule('clinic-daily-report', '30 15 * * *', $$
  select net.http_post(url := 'APP_URL/jobs/report',
    headers := '{"Authorization": "Bearer CRON_SECRET"}'::jsonb, timeout_milliseconds := 30000) $$);
