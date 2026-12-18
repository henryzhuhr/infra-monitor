#!/bin/bash
set -euo pipefail
dir=/run/infra-monitor
install -d -m 755 "$dir"
tmp=$(mktemp "$dir/pi.XXXXXX")
trap 'rm -f "$tmp"' EXIT
raw=$(/usr/bin/vcgencmd get_throttled)
[[ $raw =~ ^throttled=(0x[0-9a-fA-F]+)$ ]]
code=$(( BASH_REMATCH[1] ))
{
  echo "pi_throttled_code $code"
  flags=(undervoltage frequency_cap throttling soft_temp_limit)
  for i in 0 1 2 3; do
    for offset in 0 16; do
      printf 'pi_flag{flag="%s",offset="%s"} %d\n' "${flags[i]}" "$offset" "$((code >> (offset+i) & 1))"
    done
  done
  # Optional sensors must not prevent the rest of the snapshot from updating.
  export LC_ALL=C
  firmware() { timeout 2 /usr/bin/vcgencmd "$@" 2>/dev/null || true; }
  value=$(firmware measure_temp pmic)
  if [[ $value =~ ^temp=(-?[0-9]+[.][0-9]+) ]]; then
    echo "pi_pmic_temperature_celsius ${BASH_REMATCH[1]}"
    echo 'pi_pmic_read_success 1'
  else
    echo 'pi_pmic_read_success 0'
  fi
  for clock in arm core v3d h264 isp hevc; do
    value=$(firmware measure_clock "$clock")
    if [[ $value =~ =([0-9]+)$ ]]; then
      printf 'pi_clock_hertz{clock="%s"} %s\n' "$clock" "${BASH_REMATCH[1]}"
    fi
  done
  for rail in core sdram_c sdram_i sdram_p; do
    value=$(firmware measure_volts "$rail")
    if [[ $value =~ ^volt=([0-9.]+)V$ ]]; then
      printf 'pi_voltage_volts{rail="%s"} %s\n' "$rail" "${BASH_REMATCH[1]}"
    fi
  done
  value=$(firmware get_mem gpu)
  if [[ $value =~ ^gpu=([0-9]+)M$ ]]; then
    echo "pi_gpu_reserved_bytes $((BASH_REMATCH[1]*1048576))"
  fi
  for file in /sys/kernel/debug/dri/[0-9]*/bo_stats; do
    [[ -r $file && -e ${file%/*}/v3d_ident ]] || continue
    awk '/^allocated bos:/ {print "pi_v3d_buffers", $NF}
         /^allocated bo size/ {print "pi_v3d_buffer_bytes", $NF*1024}' "$file" || true
    break
  done
  processes=(/proc/[0-9]*)
  echo "pi_process_count ${#processes[@]}"
  awk '{split($4,n,"/"); print "pi_thread_count",n[2]}' /proc/loadavg
  if [[ -r /proc/net/wireless ]]; then
    awk '$1=="wlan0:" && $4<0 {print "pi_wifi_signal_dbm", $4+0}' /proc/net/wireless
  fi
  for nic in eth0 wlan0; do
    [[ -d /sys/class/net/$nic ]] || continue
    if read -r carrier < "/sys/class/net/$nic/carrier"; then
      printf 'pi_net_carrier{interface="%s"} %s\n' "$nic" "$carrier"
    fi
    if [[ $nic == eth0 ]] && read -r speed < /sys/class/net/eth0/speed && ((speed>0)); then
      echo "pi_ethernet_speed_bps $((speed*1000000))"
    fi
    for key in rx_packets tx_packets rx_bytes tx_bytes rx_errors tx_errors rx_dropped tx_dropped; do
      printf 'pi_net_%s_total{interface="%s"} %s\n' "$key" "$nic" "$(cat /sys/class/net/$nic/statistics/$key)"
    done
  done
  echo "pi_sample_seconds $(date +%s)"
} > "$tmp"
chmod 644 "$tmp"
mv "$tmp" "$dir/pi.prom"
