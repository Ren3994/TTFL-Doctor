from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import polars as pl
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from notif_sender.notif_manager import get_user_pick, send_telegram_message
from data.ttfl_stats import scan_boxscores, current_season
from misc.misc import TRICODE2NAME

def ordinal_fr(col: str) -> pl.Expr:
    rank = pl.col(col)
    n = rank % 100

    return (
        pl.when(n == 1)
        .then(pl.lit("BEST PICK"))
        .otherwise(pl.concat_str([rank.cast(pl.String), pl.lit("ᵉ")]))
    )

def build_message(username='admin'):

     hier = datetime.now(ZoneInfo('Europe/Paris')) - timedelta(days=1)
     pick = get_user_pick(date=hier, username=username)

     review = (scan_boxscores(current_season())
          .filter(pl.col("gameDate_ymd").dt.date() == hier.date())
          .sort('TTFL', descending=True)
          .with_columns(rank=pl.col('TTFL').rank(method='min', descending=True))
          .filter(pl.col('playerName') == pick)
          .with_columns(
               review=pl.format(
                    '{} a fait un score TTFL de {} ({})'
                    ' en {} min dans la {} ({}-{}) contre {}. Statline : '
                    '{} pts {} ast {} reb à {}/{} - {}/{} - {}/{} avec '
                    '{} stl, {} blk, {} tov ({}).',
                    pl.col('playerName'),
                    pl.col('TTFL'),
                    pl.when(pl.col('rank') == 1).then(pl.lit('✨ BEST PICK ✨'))
                        .otherwise(pl.concat_str([pl.col('rank').cast(pl.String), pl.lit("ᵉ de la nuit")])
                        ),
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
    message = build_message(username=username)
    send_telegram_message(message)
#     print(message)

if __name__ == "__main__":
    send_review(username='admin')