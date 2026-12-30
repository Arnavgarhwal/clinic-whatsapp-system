-- Run once after deploying. Replace APP_URL and CRON_SECRET; do not commit the real secret.
create extension if not exists pg_cron;
create extension if not exists pg_net;
-- every minute, so 15-minute waitlist offers expire on time
select cron.schedule('clinic-tick', '* * * * *', $$
  select net.http_post(url := 'APP_URL/jobs/tick',
    headers := '{"Authorization": "Bearer CRON_SECRET"}'::jsonb, timeout_milliseconds := 30000) $$);
-- 15:30 UTC = 9:00 pm IST
select cron.schedule('clinic-daily-report', '30 15 * * *', $$
  select net.http_post(url := 'APP_URL/jobs/report',
    headers := '{"Authorization": "Bearer CRON_SECRET"}'::jsonb, timeout_milliseconds := 30000) $$);
-- 20:30 UTC = 2:00 am IST: retention clean-up and encrypted backup
select cron.schedule('clinic-daily-backup', '30 20 * * *', $$
  select net.http_post(url := 'APP_URL/jobs/backup',
    headers := '{"Authorization": "Bearer CRON_SECRET"}'::jsonb, timeout_milliseconds := 60000) $$);
