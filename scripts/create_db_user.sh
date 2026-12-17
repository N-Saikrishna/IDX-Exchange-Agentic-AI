#!/bin/zsh
# One-time setup: creates the idx_exchange database and an idx_user login,
# then stores the idx_user password in .env. Prompts for passwords; nothing is echoed.
set -e
cd "$(dirname "$0")/.."
MYSQL=/usr/local/mysql/bin/mysql

read -s "PW?Choose a password for idx_user (letters and numbers only): "; echo
[[ "$PW" =~ ^[A-Za-z0-9]+$ ]] || { echo "Use letters and numbers only."; exit 1; }

echo "Now enter your MySQL ROOT password:"
$MYSQL -u root -p -e "
CREATE DATABASE IF NOT EXISTS idx_exchange CHARACTER SET utf8mb4;
CREATE USER IF NOT EXISTS 'idx_user'@'localhost' IDENTIFIED BY '$PW';
ALTER USER 'idx_user'@'localhost' IDENTIFIED BY '$PW';
GRANT ALL PRIVILEGES ON idx_exchange.* TO 'idx_user'@'localhost';
SET PERSIST max_allowed_packet = 1073741824;
FLUSH PRIVILEGES;"

sed -i '' "s/^MYSQL_PASSWORD=.*/MYSQL_PASSWORD=$PW/" .env
echo "Done: database idx_exchange and user idx_user created; password saved to .env"
