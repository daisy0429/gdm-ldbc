# -*- coding: utf-8 -*-
"""cli.py — gdm-bench CLI entry point."""

import click

from gdm_bench import setting
from gdm_bench.utils import logger
from gdm_bench.controller import GDMController, HealthController, DumpController
from gdm_bench.utils import run_process
from gdm_bench.stress import StressFactory, load_scenarios
from gdm_bench.scenario_loader import load_toml_scenarios, merge_scenarios


SH_COMMAND = "/bin/bash"


def common(f):
    f = click.option(
        "-f",
        "--folder",
        help="ldbc data folder, default: data/ldbc-sf1",
    )(f)
    f = click.option("-H", "--host", help="GDM host, default: 10.86.11.245")(f)
    f = click.option("-P", "--port", help="GDM Bolt port, default: 7690")(f)
    f = click.option("--port-grpc", help="GDM gRPC port, default: 9830")(f)
    f = click.option("-u", "--user", help="GDM user, default: neo4j")(f)
    f = click.option("-p", "--password", help="GDM password, default: password")(f)
    f = click.option(
        "-g",
        "--graph",
        help="GDM graph name, default: ldbc_snb",
    )(f)
    f = click.option(
        "-s",
        "--space",
        help="GDM space name, default: default",
    )(f)
    return f


@click.group()
def cli():
    pass


@cli.command(help="generate and split ldbc data")
@click.option(
    "-s",
    "--scale-factor",
    default="1",
    help="scale factor for ldbc, default: 1",
)
@click.option(
    "-og",
    "--only-generate",
    default=False,
    is_flag=True,
    help="only generate data",
)
@click.option(
    "-os",
    "--only-split",
    default=False,
    is_flag=True,
    help="only split data",
)
@click.option(
    "--output",
    help="output directory for generated data",
)
def data(scale_factor, only_generate, only_split, output):
    my_env = {"scaleFactor": str(scale_factor)}
    datagen_dir = setting.WORKSPACE_PATH / "gdm-datagen"
    if only_generate:
        command = [SH_COMMAND, datagen_dir / "scripts" / "generate-data.sh"]
        c = run_process(command, my_env)
    elif only_split:
        command = [SH_COMMAND, datagen_dir / "scripts" / "split-data.sh"]
        c = run_process(command)
    else:
        command = [SH_COMMAND, datagen_dir / "scripts" / "generate-data.sh"]
        c = run_process(command, my_env)
        if c == 0:
            command = [SH_COMMAND, datagen_dir / "scripts" / "split-data.sh"]
            b = run_process(command)
    exit(c)


@cli.command(help="health check preflight")
@click.option("--strict", is_flag=True, help="fail on any check failure")
def health(strict):
    hc = HealthController()
    ok = hc.preflight(strict=strict)
    if not ok:
        click.echo("Health check FAILED")
        exit(1)
    click.echo("Health check PASSED")


@cli.group(help="space operations")
def space():
    pass


@space.command(help="create a new space")
@common
def create(host, port, port_grpc, user, password, graph, space):
    gc = GDMController(
        space=space,
        user=user,
        password=password,
        host=host,
        port_grpc=port_grpc,
    )
    c = gc.create_space()
    if c != 0:
        exit(c)


@cli.group(help="graph operations")
def graph():
    pass


@graph.command(help="create a new graph")
@common
def create(host, port, port_grpc, user, password, graph, space):
    gc = GDMController(
        space=space,
        user=user,
        password=password,
        host=host,
        graph=graph,
        port_grpc=port_grpc,
    )
    c = gc.create_graph()
    if c != 0:
        exit(c)


@cli.command(help="import data into GDM")
@common
@click.option(
    "--bulk",
    default=True,
    is_flag=True,
    help="use bulk import",
)
@click.option(
    "--validate",
    default=True,
    is_flag=True,
    help="validate data during import",
)
@click.option(
    "-d",
    "--dry-run",
    default=False,
    is_flag=True,
    help="Dry run, just dump the manifest file",
)
def importer(folder, host, port, port_grpc, user, password, graph, space, bulk, validate, dry_run):
    gc = GDMController(
        data_folder=folder,
        space=space,
        user=user,
        password=password,
        host=host,
        graph=graph,
        port_grpc=port_grpc,
    )
    manifest_path = gc.dump_manifest()
    click.echo("Manifest generated: {}".format(manifest_path))
    if dry_run:
        return
    c = gc.import_data(manifest_path, bulk=bulk, validate=validate)
    if c != 0:
        exit(c)


@cli.group(help="stress testing")
def stress():
    pass


@stress.command()
@common
@click.option(
    "-scenario", default="all", help="run special scenario, e.g. mixed.ReadWriteMix"
)
@click.option("-c", "--controller", default="k6", help="using which test tool")
@click.option(
    "--dry-run",
    default=False,
    is_flag=True,
    help="Dry run, just dump stress testing config file",
)
@click.option("--args", help="extend args for test tool")
@click.option(
    "--preflight/--no-preflight",
    default=True,
    help="run health check before stress test",
)
def run(
    folder,
    host,
    port,
    port_grpc,
    user,
    password,
    graph,
    space,
    scenario,
    controller,
    args,
    dry_run,
    preflight,
):
    if preflight:
        hc = HealthController(host=host, port_http=setting.GDM_PORT_HTTP)
        ok = hc.preflight()
        if not ok:
            click.echo("Preflight health check failed. Aborting.")
            exit(1)

    address = f"{host or setting.GDM_HOST}:{port or setting.GDM_PORT_BOLT}"
    stress = StressFactory.gen_stress(
        _type=controller,
        folder=folder,
        address=address,
        user=user,
        password=password,
        space=space,
        graph=graph,
        scenarios=scenario,
        args=args,
        dry_run=dry_run,
    )
    stress.run()


@stress.command()
def scenarios():
    click.echo("All scenarios as below:")
    python_scenarios = load_scenarios("all")
    toml_scenarios = load_toml_scenarios()
    all_scenarios = merge_scenarios(python_scenarios, toml_scenarios)
    for s in all_scenarios:
        module = s.__module__.split(".")[-1] if hasattr(s, "__module__") else "toml"
        name = s.name
        click.echo("\t{}.{}".format(module, name))


@cli.group(help="performance report")
def report():
    pass


@report.command(help="dump the report")
@click.option(
    "-f",
    "--folder",
    help="dump the result in folder, default: latest output",
)
@click.option(
    "-o",
    "--output",
    help="dump the html to file, default: report.html",
)
@click.option(
    "-t",
    "--filetype",
    default="html",
    help="dump the report type, values should be [html, csv], default: html",
)
def export(folder, output, filetype):
    controller = DumpController()
    if folder is None:
        folder = controller.get_latest_output()
    if output is None:
        output = "report.html" if filetype == "html" else "report.csv"
    controller.export(folder=folder, output=output, filetype=filetype)


@report.command(help="launch the http report server")
@click.option("-p", "--port", default=5050, help="http server port, default: 5050")
def serve(port):
    controller = DumpController()
    controller.serve(port)


if __name__ == "__main__":
    cli()
