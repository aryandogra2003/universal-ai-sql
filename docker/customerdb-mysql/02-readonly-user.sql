-- The app connects as a read-only user: it can query Chinook and nothing else.
GRANT SELECT, SHOW VIEW ON `Chinook`.* TO 'chinook'@'%';
FLUSH PRIVILEGES;
