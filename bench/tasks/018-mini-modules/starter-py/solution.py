from dataclasses import dataclass, field
from typing import List
from callgraph import CallGraph
from checks import Checker
from lint import lint_program, unreachable_code
from machine import Machine
from nodes import MiniError, sorted_messages
from optimize import Optimizer, division_warnings
from parsing import parse
from printing import Printer
from stats import statistics
from usage import unused_bindings


@dataclass
class Report:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    optimized: List[str] = field(default_factory=list)
    output: List[str] = field(default_factory=list)
    stats: List[str] = field(default_factory=list)



def run(source: str) -> Report:
    try:
        program = parse(source)
    except MiniError as error:
        return Report(errors=[error.message])
    errors = Checker(program).run()
    if errors:
        return Report(errors=errors)
    graph = CallGraph(program)
    optimizer = Optimizer()
    optimized = optimizer.program(program)
    warnings = (
        unused_bindings(program)
        + graph.warnings()
        + unreachable_code(program)
        + lint_program(program)
        + optimizer.warnings
        + division_warnings(optimized)
    )
    return Report(
        warnings=sorted_messages(warnings),
        optimized=Printer().program(optimized),
        output=Machine(program).run(program),
        stats=statistics(program, graph),
    )

