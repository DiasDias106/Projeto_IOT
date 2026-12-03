#!/bin/sh
# Builds the configuration from the environment variables (.env) and starts the broker:
# the password file, and mosquitto.conf and acl with their ${...} names replaced by the values.
set -e

render() {   # render <template> <output>
  cp "$1" "$2"
  for var in MQTT_PORT TOPIC_PREFIX MQTT_CLIENT1_USER MQTT_PROCESSOR_USER MQTT_NODERED_USER; do
    eval "value=\$$var"
    [ -n "$value" ] || { echo "Missing environment variable: $var (see .env.example)" >&2; exit 1; }
    sed -i "s|\\\${$var}|$value|g" "$2"
  done
}
render /mosquitto/config/mosquitto.conf /mosquitto/mosquitto.conf
render /mosquitto/config/acl /mosquitto/acl

PASSWD=/mosquitto/passwd
rm -f "$PASSWD"
touch "$PASSWD"
mosquitto_passwd -b "$PASSWD" "$MQTT_CLIENT1_USER"   "$MQTT_CLIENT1_PASSWORD"
mosquitto_passwd -b "$PASSWD" "$MQTT_PROCESSOR_USER" "$MQTT_PROCESSOR_PASSWORD"
mosquitto_passwd -b "$PASSWD" "$MQTT_NODERED_USER"   "$MQTT_NODERED_PASSWORD"
chown mosquitto:mosquitto "$PASSWD" /mosquitto/acl
chmod 0700 "$PASSWD" /mosquitto/acl
chown -R mosquitto:mosquitto /mosquitto/data

exec /usr/sbin/mosquitto -c /mosquitto/mosquitto.conf
