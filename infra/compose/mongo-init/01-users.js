// Runs once, when the data volume is first created (mongo image: docker-entrypoint-initdb.d).
// atlas:          the coordinator, the only writer of the evidence store.
// atlas_agent_ro: read-only, for agents-service tools (e.g. query_experiment_evidence / HistoryReader).
const atlas = db.getSiblingDB("atlas");
atlas.createUser({
  user: "atlas",
  pwd: process.env.ATLAS_MONGO_PASSWORD || "atlas",
  roles: [{ role: "dbOwner", db: "atlas" }],
});
atlas.createUser({
  user: "atlas_agent_ro",
  pwd: process.env.ATLAS_AGENT_RO_PASSWORD || "atlas-ro",
  roles: [{ role: "read", db: "atlas" }],
});
