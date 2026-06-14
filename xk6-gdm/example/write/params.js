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
    let pk = Driver.getNextPk();
    let res = Driver.runCypherParams(
        "CREATE (n:Person {id: $pk, name: $name}) RETURN n",
        {pk: pk, name: "user" + pk}
    );
    check(res, {'Success': res === true});
}
