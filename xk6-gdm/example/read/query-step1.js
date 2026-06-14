import cypher from 'k6/x/cypher'
import {check} from 'k6'

const DbConfig = {
    address: __ENV.GDM_HOST || "10.86.11.245",
    httpPort: parseInt(__ENV.GDM_PORT_BOLT || "7690"),
    user: __ENV.GDM_USER || "neo4j",
    password: __ENV.GDM_PASSWORD || "password",
    dbName: __ENV.GDM_GRAPH || "neo4j",
}

export const Driver = cypher.Driver(DbConfig)

export default function testScenario() {
    let cql = __ENV.QueryCypher || "MATCH (n:Person {id: $id}) RETURN n";
    let dataset = __ENV.DataSet || "person.csv";
    // In real usage, params would come from CSV via shared array
    let res = Driver.runCypherParams(cql, {id: 1});
    check(res, {'Success': res === true});
}
