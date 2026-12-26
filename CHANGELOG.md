# Changes

## 0.1.0

- Guard Docker Compose up with the running service's mounts and image
  volume declarations. Compare all selected roots and their descendants.
- Check local bind sources and compare device and inode when readable.
- Report old locations, changed image paths and suggested Compose edits.
- Ship one Linux x86-64 executable with an embedded Rattle checker.

The earlier source preview was named mounttrace. Its equivalent is now
`keepmounts --check docker compose up -d`. Without --check the new
command can start services. A stop returns 78.
