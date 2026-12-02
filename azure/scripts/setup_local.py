"""Creates the blob container, queues and Cosmos DB containers on the Floci Azure emulator."""

import json
from pathlib import Path

from azure.core.exceptions import ResourceExistsError
from azure.cosmos import CosmosClient, PartitionKey
from azure.storage.blob import BlobServiceClient
from azure.storage.queue import QueueServiceClient

src = Path(__file__).resolve().parents[1] / "src"
cfg = src / "local.settings.json"
values = json.loads((cfg if cfg.exists() else src / "local.settings.example.json").read_text())["Values"]
conn = values["TRAMITES_STORAGE"]

try:
    BlobServiceClient.from_connection_string(conn).create_container("documentos")
except ResourceExistsError:
    pass
queues = QueueServiceClient.from_connection_string(conn)
for name in ("ingesta", "decisiones"):
    try:
        queues.create_queue(name)
    except ResourceExistsError:
        pass

db = CosmosClient(values["COSMOS_ENDPOINT"], values["COSMOS_KEY"]).create_database_if_not_exists("tramites")
for name in ("solicitudes", "indice"):
    db.create_container_if_not_exists(name, PartitionKey("/id"))
print("Local resources ready: blob 'documentos', queues 'ingesta'/'decisiones', cosmos 'tramites'.")
