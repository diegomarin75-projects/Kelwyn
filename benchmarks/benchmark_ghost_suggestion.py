import argparse
import os
import platform
import statistics
import sys
import time
from itertools import chain
from pathlib import Path

#Locate the project source so this script can run from any working directory.
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import history

# -------------------------------------------------------------------------------------------------------------------
# This function runs the previous four-pass implementation for comparison.
# Args:
#   History (ShellHistory): History object containing command entries.
#   CmdBuffer (string): Command prefix to search for.
#   Index (int): Suggestion index to return.
# Returns:
#   string: Selected suggestion suffix, or None when there are no matches.
# -------------------------------------------------------------------------------------------------------------------
def _PreviousGetGhostSuggestion(History,CmdBuffer,Index):
  if CmdBuffer!=History.GhostSearchString:
    CurrentPath=os.getcwd()
    History.Matches1=list(dict.fromkeys([Entry["cmd"][len(CmdBuffer):] for Entry in reversed(History.PathCommands) if Entry["cmd"].startswith(CmdBuffer) and Entry["path"]==CurrentPath and Entry["rc"]==True]))
    History.Matches2=list(dict.fromkeys([Entry["cmd"][len(CmdBuffer):] for Entry in reversed(History.PathCommands) if Entry["cmd"].startswith(CmdBuffer) and Entry["path"]==CurrentPath]))
    History.Matches3=list(dict.fromkeys([Entry["cmd"][len(CmdBuffer):] for Entry in reversed(History.PathCommands) if Entry["cmd"].startswith(CmdBuffer) and Entry["rc"]==True]))
    History.Matches4=list(dict.fromkeys([Entry["cmd"][len(CmdBuffer):] for Entry in reversed(History.PathCommands) if Entry["cmd"].startswith(CmdBuffer)]))
    History.GhostMatches=list(dict.fromkeys(chain(History.Matches1,History.Matches2,History.Matches3,History.Matches4)))
    History.GhostSearchString=CmdBuffer
  if len(History.GhostMatches)==0:
    return None
  return History.GhostMatches[Index%len(History.GhostMatches)]

# -------------------------------------------------------------------------------------------------------------------
# This function creates a deterministic history with duplicates and mixed priorities.
# Args:
#   HistorySize (int): Number of history entries to generate.
#   CurrentPath (string): Path used for current-directory entries.
# Returns:
#   list: Synthetic history entries for the benchmark.
# -------------------------------------------------------------------------------------------------------------------
def _BuildHistory(HistorySize,CurrentPath):
  Prefixes=["git checkout","python run","kelwyn inspect","build target"]
  UniqueCommandCount=max(1,HistorySize//5)
  OtherPath=os.path.join(CurrentPath,"other")
  PathCommands=[]
  for Index in range(HistorySize):
    Prefix=Prefixes[Index%len(Prefixes)]
    CommandIndex=Index%UniqueCommandCount
    Command=f"{Prefix} action_{CommandIndex:05d}"
    EntryPath=CurrentPath if Index%3!=0 else OtherPath
    RetCode=True if Index%4 in [0,1] else False
    PathCommands.append({"path":EntryPath,"rc":RetCode,"cmd":Command})
  return PathCommands,Prefixes,UniqueCommandCount

# -------------------------------------------------------------------------------------------------------------------
# This function creates changing command prefixes like successive Backspaces.
# Args:
#   Prefixes (list): Command prefixes represented in the generated history.
#   UniqueCommandCount (int): Number of unique commands in each prefix group.
# Returns:
#   list: Query prefixes in backspace-like order.
# -------------------------------------------------------------------------------------------------------------------
def _BuildQueries(Prefixes,UniqueCommandCount):
  Queries=[]
  for Prefix in Prefixes:
    Command=f"{Prefix} action_{UniqueCommandCount-1:05d}"
    for End in range(len(Command),len(Prefix)-1,-1):
      Queries.append(Command[:End])
  return Queries

# -------------------------------------------------------------------------------------------------------------------
# This function creates an isolated history object for a single benchmark run.
# Args:
#   PathCommands (list): Synthetic command history entries.
# Returns:
#   ShellHistory: Uninitialized history instance populated with benchmark data.
# -------------------------------------------------------------------------------------------------------------------
def _CreateHistory(PathCommands):
  Instance=history.ShellHistory.__new__(history.ShellHistory)
  Instance.PathCommands=PathCommands
  Instance.GhostSearchString=None
  Instance.GhostMatches=[]
  return Instance

# -------------------------------------------------------------------------------------------------------------------
# This function checks that both implementations return identical ranked matches.
# Args:
#   PathCommands (list): Synthetic command history entries.
#   Queries (list): Command prefixes to verify.
# Returns:
#   None
# -------------------------------------------------------------------------------------------------------------------
def _CheckEquivalent(PathCommands,Queries):
  Previous=_CreateHistory(PathCommands)
  Current=_CreateHistory(PathCommands)
  for Index,Query in enumerate(Queries):
    _PreviousGetGhostSuggestion(Previous,Query,Index)
    Current.GetGhostSuggestion(Query,Index)
    if Previous.GhostMatches!=Current.GhostMatches:
      raise AssertionError(f"Different matches for query {Query!r}")

# -------------------------------------------------------------------------------------------------------------------
# This function measures average time per query for one implementation.
# Args:
#   GetSuggestion (callable): Implementation to benchmark.
#   PathCommands (list): Synthetic command history entries.
#   Queries (list): Changing command prefixes to search.
# Returns:
#   float: Average nanoseconds per query for this round.
# -------------------------------------------------------------------------------------------------------------------
def _RunRound(GetSuggestion,PathCommands,Queries):
  Instance=_CreateHistory(PathCommands)
  Start=time.perf_counter_ns()
  for Index,Query in enumerate(Queries):
    GetSuggestion(Instance,Query,Index)
  return (time.perf_counter_ns()-Start)/len(Queries)

# -------------------------------------------------------------------------------------------------------------------
# This function parses benchmark options and validates their ranges.
# Args:
#   None
# Returns:
#   argparse.Namespace: Validated benchmark options.
# -------------------------------------------------------------------------------------------------------------------
def _ParseArguments():
  Parser=argparse.ArgumentParser(description="Compare old and current ghost suggestion search performance.")
  Parser.add_argument("--history-size",type=int,default=25000,help="Synthetic history entries (default: 25000)")
  Parser.add_argument("--rounds",type=int,default=5,help="Timed rounds per implementation (default: 5)")
  Args=Parser.parse_args()
  if Args.history_size<1 or Args.rounds<1:
    Parser.error("--history-size and --rounds must be positive")
  return Args

# -------------------------------------------------------------------------------------------------------------------
# This function runs the equivalence check, benchmark rounds, and prints the results.
# Args:
#   None
# Returns:
#   None
# -------------------------------------------------------------------------------------------------------------------
def Main():
  Args=_ParseArguments()
  CurrentPath=os.getcwd()
  PathCommands,Prefixes,UniqueCommandCount=_BuildHistory(Args.history_size,CurrentPath)
  Queries=_BuildQueries(Prefixes,UniqueCommandCount)
  _CheckEquivalent(PathCommands,Queries)

  Implementations=[
    ("Previous (four passes)",_PreviousGetGhostSuggestion),
    ("Current (one pass)",lambda Instance,Query,Index: Instance.GetGhostSuggestion(Query,Index))
  ]
  Timings={Name:[] for Name,_ in Implementations}
  for RoundIndex in range(Args.rounds):
    RoundImplementations=Implementations if RoundIndex%2==0 else list(reversed(Implementations))
    for Name,GetSuggestion in RoundImplementations:
      Timings[Name].append(_RunRound(GetSuggestion,PathCommands,Queries))

  PreviousTime=statistics.median(Timings["Previous (four passes)"])
  CurrentTime=statistics.median(Timings["Current (one pass)"])
  Speedup=PreviousTime/CurrentTime
  Improvement=(1-CurrentTime/PreviousTime)*100
  print(f"Python: {platform.python_version()}")
  print(f"History entries: {len(PathCommands):,}")
  print(f"Distinct changing-prefix queries per round: {len(Queries):,}")
  print(f"Rounds: {Args.rounds}")
  print("Match ordering equivalence: passed")
  print(f"Previous (four passes): {PreviousTime/1000:,.2f} us/query")
  print(f"Current (one pass):     {CurrentTime/1000:,.2f} us/query")
  print(f"Speedup: {Speedup:.2f}x ({Improvement:.1f}% less time/query)")

# -------------------------------------------------------------------------------------------------------------------
# This block starts the benchmark when the script is run directly.
# -------------------------------------------------------------------------------------------------------------------
if __name__=="__main__":
  Main()
