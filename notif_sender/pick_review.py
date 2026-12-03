from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import polars as pl
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from notif_sender.notif_manager import get_user_pick, send_telegram_message
from data.ttfl_stats import scan_boxscores, current_season, scan_schedule, scan_rosters
from fetchers.boxscore_fetcher import get_boxscores
from misc.misc import TRICODE2NAME

def ordinal_fr(col: str) -> pl.Expr:
    rank = pl.col(col)
    n = rank % 100

    return (
        pl.when(n == 1)
        .then(pl.lit("BEST PICK"))
        .otherwise(pl.concat_str([rank.cast(pl.String), pl.lit("ᵉ")]))
    )

def fetch_from_boxscores(pick, hier):
    player_boxscore = (scan_boxscores(current_season())
          .filter(pl.col("gameDate_ymd").dt.date() == hier.date())
          .sort('TTFL', descending=True)
          .with_columns(rank=pl.col('TTFL').rank(method='min', descending=True))
          .filter(pl.col('playerName') == pick)
          .collect()
    )
    return player_boxscore

def fetch_from_nba(pick, hier):

    team = (scan_rosters(current_season())
            .filter(pl.col('playerName') == pick)
            .select('teamTricode')
            .collect()
            .item(0, 0)
    )

    gameId, homeTeam, awayTeam = (scan_schedule()
         .filter(
            ( pl.col('homeTeam') == team) | (pl.col('awayTeam') == team),
             pl.col('gameDate_ymd').dt.date() == hier.date()
                 )
         .select(['gameId', 'homeTeam', 'awayTeam'])
         .collect()
         .row(0)
         )
    proxy = os.environ.get('PROXY_URL', None)
    if proxy is None:
        raise ValueError('Could not load .env file')
    boxscore = get_boxscores(game_date=hier, game_id=gameId, 
                             home_team=homeTeam, visitor_team=awayTeam, proxy=proxy)
    player_boxscore = (pl.LazyFrame(boxscore)
          .filter(pl.col('playerName') == pick)
    )
    return player_boxscore
    
def build_message(player_boxscore: pl.LazyFrame, from_nba=False):
          
     review = (player_boxscore
                .sort('TTFL', descending=True)
                .with_columns(rank=pl.col('TTFL').rank(method='min', descending=True))
                .with_columns(
                    review=pl.format(
                            '{} a fait un score TTFL de {}{}'
                            ' en {} min dans la {} ({}-{}) contre {}. Statline : '
                            '{} pts {} ast {} reb à {}/{} - {}/{} - {}/{} avec '
                            '{} stl, {} blk, {} tov ({}).',
                            pl.col('playerName'),
                            pl.col('TTFL'),
                            (
                                pl.lit('(') + 
                                pl.when(pl.col('rank') == 1).then(pl.lit('✨ BEST PICK ✨'))
                                .otherwise(pl.concat_str([pl.col('rank').cast(pl.String), pl.lit("ᵉ de la nuit")])) +
                                pl.lit(')')
                            ) if not from_nba else pl.lit(''),
                            (pl.col('seconds') / 60).floor().cast(pl.Int64),
                            pl.when(pl.col('win') == 1).then(pl.lit('victoire')).otherwise(pl.lit('défaite')),
                            pl.col('teamPoints'),
                            pl.col('opponentPoints'),
                            pl.when( pl.col('opponent').is_in(['MIA', 'ORL', 'UTA', 'OKC']))
                                .then(pl.lit('le ') + pl.col('opponent').replace_strict(TRICODE2NAME))
                                .otherwise(pl.lit('les ') + pl.col('opponent').replace_strict(TRICODE2NAME)
                            ),
                            pl.col('points'),
                            pl.col('assists'),
                            pl.col('reboundsTotal'),
                            pl.col('fieldGoalsMade'),
                            pl.col('fieldGoalsAttempted'),
                            pl.col('threePointersMade'),
                            pl.col('threePointersAttempted'),
                            pl.col('freeThrowsMade'),
                            pl.col('freeThrowsAttempted'),
                            pl.col('steals'),
                            pl.col('blocks'),
                            pl.col('turnovers'),
                            pl.when(pl.col('plusMinusPoints') > 0)
                            .then(pl.concat_str([pl.lit('+'), pl.col('plusMinusPoints').cast(pl.Int64).cast(pl.String)]))
                            .otherwise(pl.col('plusMinusPoints').cast(pl.Int64).cast(pl.String))
                    )
                )
                .select('review')
                .collect()
                .item(0, 0)
                )
     
     return review

def send_review(username='admin'):
    hier = datetime.now(ZoneInfo('Europe/Paris')) - timedelta(days=1)
    pick = get_user_pick(date=hier, username=username)
    
    from_nba = False
    bs = fetch_from_boxscores(pick, hier)
    if bs.is_empty:
        from_nba = True
        bs = fetch_from_nba(pick, hier)

    message = build_message(bs, from_nba=from_nba)
    send_telegram_message(message)
    # print(message)

if __name__ == "__main__":
    send_review(username='admin')