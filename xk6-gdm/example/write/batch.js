import cypher from 'k6/x/cypher'
import {check} from 'k6'

const DbConfig = {
    address: __ENV.GDM_HOST || "10.86.11.245",
    httpPort: parseInt(__ENV.GDM_PORT_BOLT || "7690"),
    user: __ENV.GDM_USER || "neo4j",
    password: __ENV.GDM_PASSWORD || "password",
    dbName: __ENV.GDM_GRAPH || "neo4j",
    batchSize: parseInt(__ENV.BATCH_SIZE || "100"),
}

export const Driver = cypher.Driver(DbConfig)

export default function testScenario() {
    for (let i = 0; i < 10; i++) {
        Driver.appendCypher();
    }
    check(true, {'batch appended': true});
}

export function teardown() {
    Driver.appendCypherDone();
}
