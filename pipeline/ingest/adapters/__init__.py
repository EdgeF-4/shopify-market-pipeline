"""Source adapters. Each adapter pulls raw payloads from one source. In offline
mock mode they read committed seed files; the interface matches what a real HTTP
client would return so a live adapter is a drop in replacement."""
