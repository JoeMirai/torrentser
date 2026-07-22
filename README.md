# Neon Harbor

A cyber-dark local web app for discovering **lawfully distributed torrents** from open-media sources. It currently searches the Internet Archive's public-domain and open-source movie collections and creates both magnet links and `.torrent` downloads.

## Run

Requires Python 3.10+ and no third-party packages.

```bash
python3 server.py
```

Open <http://localhost:8787>.

Or launch/restart it and open your browser automatically:

```bash
./run.sh
```

## Scope

The app intentionally does not scrape piracy indexes. Results are restricted to public-domain/open-media collections. Availability is represented by Archive download counts; many Archive trackers do not expose reliable live seeder/leecher scrape statistics, so unknown peer counts are shown honestly as `—`.
