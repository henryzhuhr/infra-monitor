# frozen_string_literal: true

require 'yaml'

abort "[ERROR] Provide at least one target YAML file" if ARGV.empty?

ARGV.each do |path|
  name = File.basename(path)
  groups = YAML.safe_load(File.read(path))
  network = name.start_with?('network.')
  abort "[ERROR] #{name} must be a list. Host lists cannot be empty" unless groups.is_a?(Array) && (network || !groups.empty?)

  seen = {}
  groups.each_with_index do |group, index|
    prefix = "[ERROR] #{name}, group #{index + 1}"
    abort "#{prefix}: expected a mapping" unless group.is_a?(Hash)
    targets = group['targets']
    labels = group['labels']
    unless targets.is_a?(Array) && !targets.empty? && targets.all? { |v| v.is_a?(String) && !v.strip.empty? }
      abort "#{prefix}: targets must be a nonempty list of nonblank strings"
    end
    unless labels.is_a?(Hash) && labels.values.all? { |v| v.is_a?(String) && !v.strip.empty? }
      abort "#{prefix}: labels must be a mapping with nonblank string values"
    end
    if network
      abort "#{prefix}: set labels.module to ping, dns, tcp, ssh, http, https or wan_https" unless %w[ping dns tcp ssh http https wan_https].include?(labels['module'])
    else
      abort "#{prefix}: missing labels.device" unless labels['device']
    end
    if labels.keys.any? { |k| !k.is_a?(String) || !k.match?(/\A[a-zA-Z_][a-zA-Z0-9_]*\z/) }
      abort "#{prefix}: invalid label name"
    end
    if labels.key?('__scrape_interval__') && !labels['__scrape_interval__'].match?(/\A[1-9]\d*(ms|s|m|h|d|w|y)\z/)
      abort "#{prefix}: invalid __scrape_interval__ duration"
    end
    targets.each do |target|
      key = [network ? labels['module'] : 'node', target]
      abort "#{prefix}: duplicate target already defined in group #{seen[key]}" if seen.key?(key)
      seen[key] = index + 1
    end
  end
  puts "[INFO] #{name}: #{groups.sum { |g| g['targets'].size }} target(s)"
rescue Psych::SyntaxError => e
  abort "[ERROR] #{name}: YAML syntax error at line #{e.line}, column #{e.column}. Check indentation and punctuation"
rescue Errno::ENOENT
  abort "[ERROR] File not found: #{name}"
rescue Errno::EACCES
  abort "[ERROR] Permission denied reading #{name}"
rescue Psych::Exception, SystemCallError
  abort "[ERROR] Cannot read or parse #{name}"
end
