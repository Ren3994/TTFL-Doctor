from supabase import create_client
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
import polars as pl
import requests
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from update_manager.injury_report_manager import update_injury_report
from data.ttfl_stats import is_game_type, latest_season, scan_schedule

def get_client():
    url, key = os.environ.get('SUPABASE_URL', None), os.environ.get('SUPABASE_KEY', None)

    if url is None or key is None:
        raise ValueError('Could not load .env file')
    
    return create_client(url, key)

def get_user_pick(date=None, username='admin'):
    
    if date is None:
        date = datetime.now(ZoneInfo("Europe/Paris"))
    elif isinstance(date, str):
        try:
            date = datetime.strptime(date, '%d/%m/%Y')
        except:
            raise ValueError('Wrong date format. Try datetime object or %d/%m/%Y')

    date_str = date.strftime('%d/%m/%Y')

    conn = get_client()
    try:
        admin_picks = pd.DataFrame(list((conn.table('ttfl_doctor_user_picks').select("picks")
                                                .eq("username", username)
                                                .execute()).data[0]['picks'].items()), 
                                                columns=['datePick', 'joueur'])
        
        pick_ajd = admin_picks.loc[admin_picks['datePick'] == date_str, 'joueur']

        if pick_ajd.empty:
            return None
        
        pick = pick_ajd.iloc[0]
        return pick
    
    except IndexError:
        raise IndexError('Some wrong parameters')
    except:
        return 'SB error'
    
def get_next_game():
    now = datetime.now(ZoneInfo('Europe/Paris'))
    now_nba_time = (datetime.now(ZoneInfo('America/Los_Angeles')) + 
                    timedelta(hours=2)).strftime('%d/%m/%Y')

    next_game_ts = (scan_schedule()
         .filter(
             pl.col('gameDate') == now_nba_time,
             is_game_type()
         )
         .with_columns(
             paris_time=pl.col('gameDateTimeUTC').str.to_datetime(time_zone="UTC")
                                                 .dt.convert_time_zone('Europe/Paris')
         )
         .with_columns(
             diff_dt = pl.col('paris_time') - now
             )
         .select('diff_dt')
         .sort('diff_dt')
         .collect()
        )

    if next_game_ts.is_empty():
        return 'Not today', 'Pas de match aujourd\'hui'
    else:
        next_game_ts = next_game_ts.item(0, 0)

    if next_game_ts < timedelta(minutes=1):
        return 'Started', ''

    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0)
    dt_to_midnight = midnight - now

    is_soon = (next_game_ts < timedelta(hours=1)
          or dt_to_midnight < timedelta(hours=1))
    
    tot_min = next_game_ts.total_seconds() // 60
    next_game = 'Le prochain match est dans {:.0f}h et {:.0f}m.'.format(*divmod(tot_min, 60))
    
    return is_soon, next_game

def send_telegram_message(message):
    TOKEN, CHAT_ID = os.environ.get('TELEGRAM_TOKEN', None), os.environ.get('TELEGRAM_CHAT_ID', None)

    if TOKEN is None or CHAT_ID is None:
        raise ValueError('Could not load values')

    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": message},
        timeout=10,
    )
    r.raise_for_status()

def send_update(msg_if_ok=False, date=None, username='admin'):

    soon, str_soon = get_next_game()
    if soon in ['Not today', 'Started']:
        return
    
    df_inj = update_injury_report(return_df=True)
    pick = get_user_pick(date=date, username=username)

    if pick is None:
        message = 'Aucun joueur n\'a été pick aujourd\'hui.' + (f"\n{str_soon}" if soon else "")
    elif pick == 'SB error':
        message = 'Impossible de charger le pick de supabase'
    elif df_inj.empty:
        message = 'Impossible de télécharger les joueurs blessés'
    else:
        df_pick = df_inj.loc[df_inj['player_name'] == pick]

        if df_pick.empty:
            if not msg_if_ok and not soon:
                return
            first = df_inj.iloc[0]
            message = (f"{pick} n'est pas blessé (MàJ le {first['dt_fetch'].strftime('%d %b. à %Hh%M')} "
                        f"chez {first['source']}).")
        else:
            message = (df_pick['player_name'] + ' est ' + df_pick['simplified_status'].str.lower() + 
                        ' (MàJ le ' + df_pick['dt_fetch'].dt.strftime('%d %b. à %Hh%M') + ' chez ' + 
                        df_pick['source'] + ').\n\nDétails : ' + df_pick['details']).iloc[0]
            
        message += f"\n{str_soon}" if soon else ""
    
    send_telegram_message(message)
    # print(message)

if __name__ == '__main__':
    send_update(msg_if_ok=False, username='admin')