// Official Mongo image runs this only when initializing an empty data volume.
// Password rotation must update database users as well as Secrets; reapplying
// a Secret does not rerun this initializer on an existing PVC.
const atlas = db.getSiblingDB('atlas');
for (const [user, variable, role] of [
  ['atlas', 'ATLAS_MONGO_PASSWORD', 'readWrite'],
  ['atlas_agent_ro', 'ATLAS_AGENT_RO_PASSWORD', 'read'],
]) {
  const password = process.env[variable];
  if (!password) throw new Error('Missing required variable: ' + variable);
  atlas.createUser({user, pwd: password, roles: [{role, db: 'atlas'}]});
}
