#!/bin/bash
# ==================================================================================================
# THIRD SERVICE - Database (MySQL)
# 02_users.sh: one database user per service, each with only the rights it needs.
# ==================================================================================================
# One user per service, all required to use TLS.
# Only the Processor writes the data; ML reads everything and writes only the profiles
# (station_clusters, trip_profiles) and the choice of k (k_choice); Node-RED only reads.
set -e

mysql -uroot -p"$MYSQL_ROOT_PASSWORD" <<SQL
-- Processor: the only service that writes the data
CREATE USER IF NOT EXISTS '${DB_PROCESSOR_USER}'@'%' IDENTIFIED BY '${DB_PROCESSOR_PASSWORD}' REQUIRE SSL;
GRANT SELECT, INSERT, UPDATE, DELETE ON \`${MYSQL_DATABASE}\`.* TO '${DB_PROCESSOR_USER}'@'%';

-- ML: reads everything, writes only the profile tables
CREATE USER IF NOT EXISTS '${DB_ML_USER}'@'%' IDENTIFIED BY '${DB_ML_PASSWORD}' REQUIRE SSL;
GRANT SELECT ON \`${MYSQL_DATABASE}\`.* TO '${DB_ML_USER}'@'%';
GRANT INSERT, DELETE ON \`${MYSQL_DATABASE}\`.station_clusters TO '${DB_ML_USER}'@'%';
GRANT INSERT, DELETE ON \`${MYSQL_DATABASE}\`.trip_profiles TO '${DB_ML_USER}'@'%';
GRANT INSERT, DELETE ON \`${MYSQL_DATABASE}\`.k_choice TO '${DB_ML_USER}'@'%';

-- Node-RED: read only
CREATE USER IF NOT EXISTS '${DB_NODERED_USER}'@'%' IDENTIFIED BY '${DB_NODERED_PASSWORD}' REQUIRE SSL;
GRANT SELECT ON \`${MYSQL_DATABASE}\`.* TO '${DB_NODERED_USER}'@'%';

FLUSH PRIVILEGES;
SQL
