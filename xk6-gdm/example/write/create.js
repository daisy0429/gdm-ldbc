import cypher from 'k6/x/cypher'
import {check} from 'k6'
import { sleep } from 'k6';

const DbConfig = {
    address: __ENV.GDM_HOST || "10.86.11.245",
    httpPort: parseInt(__ENV.GDM_PORT_BOLT || "7690"),
    user: __ENV.GDM_USER || "neo4j",
    password: __ENV.GDM_PASSWORD || "password",
    dbName: __ENV.GDM_GRAPH || "neo4j",
}

export const Driver = cypher.Driver(DbConfig)

export default function testScenario() {
    let res = Driver.runCypher("CREATE (n:Person {id: 1, name: 'test'}) RETURN n");
    check(res, {'Success': res === true});
}
