"""Source adapters. The included adapters read committed seed files and return a
shared internal record shape. A live adapter can target that shape but would also
need source-specific authentication, pagination, retries, and rate limits."""
