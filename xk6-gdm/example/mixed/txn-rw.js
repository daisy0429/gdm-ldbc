import cypher from 'k6/x/cypher'
import {check} from 'k6'

const DbConfig = {
    address: __ENV.GDM_HOST || "10.86.11.245",
    httpPort: parseInt(__ENV.GDM_PORT_BOLT || "7690"),
    user: __ENV.GDM_USER || "neo4j",
    password: __ENV.GDM_PASSWORD || "password",
    dbName: __ENV.GDM_GRAPH || "neo4j",
    maxTransactionPoolSize: parseInt(__ENV.TXN_POOL_SIZE || "50"),
}

export const Driver = cypher.TxnDriver(DbConfig)

export default function testScenario() {
    let pk = Driver.getNextPk();
    let writeRes = Driver.runTxnCypherWithPool(
        "CREATE (n:TestNode {id: " + pk + "}) RETURN n"
    );
    check(writeRes, {'WriteSuccess': writeRes === true});
    
    let readRes = Driver.runTxnCypherWithPool(
        "MATCH (n:TestNode {id: " + pk + "}) RETURN n"
    );
    check(readRes, {'ReadSuccess': readRes === true});
}

export function teardown() {
    Driver.closeAllTxn();
}
