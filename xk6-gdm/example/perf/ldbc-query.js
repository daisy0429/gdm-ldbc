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
    let queryName = __ENV.QueryCypherName || "default";
    let cql = __ENV.QueryCypher || "MATCH (n) RETURN COUNT(n)";
    let dataset = __ENV.DataSet || "demo";
    
    let res = Driver.runCypher(cql);
    check(res, {'Success': res === true});
}
