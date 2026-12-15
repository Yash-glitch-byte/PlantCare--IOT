"""Single-device starter. Set separate dashboard/device tokens before running."""
import os, secrets, time, math, re
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, Depends, BackgroundTasks
import telegram_alerts as telegram
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.engine import make_url
from sqlalchemy import create_engine, MetaData, Table, Column, String, Float, Integer, JSON, select, insert, update, desc

DEVICE = os.environ.get('DEVICE_TOKEN','')
ADMIN = os.environ.get('DASHBOARD_TOKEN','')
if min(len(DEVICE),len(ADMIN)) < 24 or DEVICE == ADMIN:
    raise RuntimeError('Set separate DEVICE_TOKEN and DASHBOARD_TOKEN (at least 24 characters each).')
url = os.getenv('DATABASE_URL','sqlite:///./plantcare.db')
if url.startswith('postgresql://'): url = url.replace('postgresql://','postgresql+psycopg://',1)
# Allow an explicit project reference to resolve the literal Supabase URI template
# without copying or printing the existing database password.
url = make_url(url)
if (url.get_backend_name() == 'postgresql'
        and (url.host or '').endswith('.pooler.supabase.com')
        and url.username == 'postgres.PROJECT_REF'):
    project_ref = os.getenv('SUPABASE_PROJECT_REF', '')
    if not re.fullmatch(r'[a-z0-9]{20}', project_ref):
        raise RuntimeError('Replace PROJECT_REF in DATABASE_URL or set SUPABASE_PROJECT_REF.')
    url = url.set(username='postgres.' + project_ref)
engine = create_engine(url, pool_pre_ping=True)
md = MetaData()
settings = Table('settings',md,Column('id',Integer,primary_key=True),Column('value',JSON,nullable=False))
latest = Table('latest',md,Column('specimen',String,primary_key=True),Column('value',JSON,nullable=False))
history = Table('history',md,Column('id',Integer,primary_key=True),Column('specimen',String,index=True),Column('ts',Float,index=True),Column('value',JSON,nullable=False))
watering = Table('watering',md,Column('id',Integer,primary_key=True),Column('specimen',String,index=True),Column('ts',Float),Column('note',String))
md.create_all(engine)
PROFILES = {
 'jade':{'name':'Jade plant','water':'Allow soil to dry between waterings; check deeper soil and drainage.','light':'Bright light; darkness at night is normal.','low':20,'high':85},
 'aloe':{'name':'Aloe vera','water':'Allow soil to dry before watering.','light':'Bright light.','low':20,'high':85},
 'snake':{'name':'Snake plant','water':'Allow soil to dry before watering.','light':'Bright indirect light is suitable.','low':20,'high':85},
 'pothos':{'name':'Money plant (pothos)','water':'Check whether the top soil layer has dried.','light':'Bright indirect light.','low':30,'high':85},
 'tulsi':{'name':'Tulsi','water':'Check soil regularly; avoid waterlogging.','light':'Sunny location.','low':35,'high':85},
}
class Config(BaseModel):
    specimen: str = Field(default='jade-1',pattern=r'^[a-zA-Z0-9_-]{1,40}$')
    plant: str = 'jade'
    dry: int = Field(default=3258,ge=0,le=4095)
    wet: int = Field(default=1086,ge=0,le=4095)
    calibrated: bool = False
    low: int = Field(default=20,ge=0,le=100)
    high: int = Field(default=85,ge=0,le=100)
    revision: int = 1
    @model_validator(mode='after')
    def check(self):
        if self.plant not in PROFILES or self.dry<=self.wet or self.low>=self.high: raise ValueError('Invalid plant or threshold ordering')
        return self
class Reading(BaseModel):
    specimen: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,40}$')
    revision: int = Field(ge=1)
    soil_raw: int = Field(ge=0,le=4095)
    temperature: float|None = Field(default=None,ge=-40,le=85,allow_inf_nan=False)
    pressure: float|None = Field(default=None,ge=300,le=1200,allow_inf_nan=False)
    lux: float|None = Field(default=None,ge=0,allow_inf_nan=False)
class Water(BaseModel):
    note: str = Field(default='',max_length=200)
with engine.begin() as c:
    if c.execute(select(settings.c.id)).first() is None: c.execute(insert(settings).values(id=1,value=Config().model_dump()))
app=FastAPI(title='PlantCare IoT')
def auth_device(x_device_token: str=Header(default='')):
    if not secrets.compare_digest(x_device_token,DEVICE): raise HTTPException(401,'Invalid device token')
def auth_admin(x_dashboard_token: str=Header(default='')):
    if not secrets.compare_digest(x_dashboard_token,ADMIN): raise HTTPException(401,'Invalid dashboard token')
def config(c): return Config.model_validate(c.execute(select(settings.c.value).where(settings.c.id==1)).scalar_one())
@app.get('/')
def home(): return FileResponse(Path(__file__).parent/'static/index.html', headers={'Cache-Control':'no-store'})
@app.get('/api/config',dependencies=[Depends(auth_device)])
def get_config():
    with engine.connect() as c: return config(c)
@app.post('/api/readings',dependencies=[Depends(auth_device)])
def post_reading(r:Reading, background_tasks:BackgroundTasks):
    with engine.begin() as c:
        if telegram.ENABLED:
            # Serialize alert decisions using the existing private configuration row.
            c.execute(select(settings.c.id).where(settings.c.id==1).with_for_update()).scalar_one()
        cfg=config(c)
        if r.specimen!=cfg.specimen or r.revision!=cfg.revision: raise HTTPException(409,'Refresh configuration')
        m=max(0,min(100,100*(cfg.dry-r.soil_raw)/(cfg.dry-cfg.wet)))
        flags=[]
        if m<cfg.low: flags.append('Check whether soil needs water' if cfg.calibrated else 'Low relative moisture (demo threshold)')
        elif m>cfg.high: flags.append('Check drainage / excess moisture' if cfg.calibrated else 'High relative moisture (demo threshold)')
        if r.temperature is None or r.pressure is None or r.lux is None: flags.append('Digital sensor unavailable')
        if r.temperature is not None and r.temperature>35: flags.append('High temperature (demo threshold)')
        if r.temperature is not None and r.temperature<10: flags.append('Low temperature (demo threshold)')
        v=r.model_dump()|{'timestamp':time.time(),'moisture':round(m,1),'plant':cfg.plant,'calibrated':cfg.calibrated,'flags':flags,'source':'physical','dry':cfg.dry,'wet':cfg.wet}
        prev=c.execute(select(latest.c.value).where(latest.c.specimen==cfg.specimen)).scalar_one_or_none()
        if prev is None: c.execute(insert(latest).values(specimen=cfg.specimen,value=v))
        else: c.execute(update(latest).where(latest.c.specimen==cfg.specimen).values(value=v))
        last=c.execute(select(history.c.value).where(history.c.specimen==cfg.specimen).order_by(desc(history.c.ts)).limit(1)).scalar_one_or_none()
        if last is None or v['timestamp']-last['timestamp']>=300 or v['flags']!=last['flags'] or v['revision']!=last['revision']:
            c.execute(insert(history).values(specimen=cfg.specimen,ts=v['timestamp'],value=v))
        if telegram.ENABLED:
            old=c.execute(select(settings.c.value).where(settings.c.id==2)).scalar_one_or_none()
            condition=telegram.alert_condition(cfg,v)
            alert_state,due=telegram.advance_alert(old, cfg.specimen+'|'+str(cfg.revision), condition,v['timestamp'])
            if old is None: c.execute(insert(settings).values(id=2,value=alert_state))
            else: c.execute(update(settings).where(settings.c.id==2).values(value=alert_state))
            if due: background_tasks.add_task(telegram.send_message,telegram.alert_text(cfg,v,condition))
    return {'ok':True}
@app.get('/api/dashboard',dependencies=[Depends(auth_admin)])
def dashboard():
    with engine.connect() as c:
        cfg=config(c)
        v=c.execute(select(latest.c.value).where(latest.c.specimen==cfg.specimen)).scalar_one_or_none()
        rows=c.execute(select(history.c.value).where(history.c.specimen==cfg.specimen).order_by(desc(history.c.ts)).limit(288)).scalars().all()
        logs=c.execute(select(watering.c.ts,watering.c.note).where(watering.c.specimen==cfg.specimen).order_by(desc(watering.c.ts)).limit(30)).mappings().all()
    return {'config':cfg,'profiles':PROFILES,'latest':v,'history':list(reversed(rows)),'watering':[dict(x) for x in logs],'telegram':{'configured':telegram.ENABLED}}
@app.put('/api/dashboard/config',dependencies=[Depends(auth_admin)])
def set_config(v:Config):
    with engine.begin() as c:
        old=config(c)
        if v.revision!=old.revision: raise HTTPException(409,'Refresh dashboard')
        if v.plant!=old.plant and v.specimen==old.specimen: raise HTTPException(400,'Use a new specimen ID when changing species')
        prev=c.execute(select(latest.c.value).where(latest.c.specimen==v.specimen)).scalar_one_or_none()
        if prev and prev['plant']!=v.plant: raise HTTPException(400,'Specimen ID belongs to another species')
        v.revision=old.revision+1
        c.execute(update(settings).where(settings.c.id==1).values(value=v.model_dump()))
    return v
@app.post('/api/dashboard/watering',dependencies=[Depends(auth_admin)])
def log_water(v:Water):
    with engine.begin() as c: c.execute(insert(watering).values(specimen=config(c).specimen,ts=time.time(),note=v.note))
    return {'ok':True}

@app.post('/api/dashboard/telegram/test',dependencies=[Depends(auth_admin)])
def test_telegram():
    if not telegram.ENABLED: raise HTTPException(503,'Telegram is not configured on Render.')
    now=time.time()
    with engine.begin() as c:
        c.execute(select(settings.c.id).where(settings.c.id==1).with_for_update()).scalar_one()
        old=c.execute(select(settings.c.value).where(settings.c.id==2)).scalar_one_or_none()
        v=dict(old or {})
        if now-v.get('test_attempt',0)<60: raise HTTPException(429,'Wait 60 seconds between test messages.')
        v['test_attempt']=now
        if old is None: c.execute(insert(settings).values(id=2,value=v))
        else: c.execute(update(settings).where(settings.c.id==2).values(value=v))
    if not telegram.send_message('PlantCare test — phone notifications are connected.'):
        raise HTTPException(502,'Telegram rejected the test or could not be reached. Check the bot and chat settings.')
    return {'ok':True}
