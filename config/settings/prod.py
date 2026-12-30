from .base import * 
from .base import MIDDLEWARE , env

#do not upload online 

DEBUG = False
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")


#http ngix hesaders

HTTPS = env.bool("HTTPS", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "Https")
SECURE_SSL_REDIRECT = HTTPS
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS

# MAIL SERVER

EMAIL_TIMOUT = 10

#THE REALLADDRESS FOR LOG

MIDDLEWARE = ["config.midlleware.RealAddress", *MIDDLEWARE]

#DEBUG RIGHTS IN THE SERER JOURNAL

LOGGING = {
    "version" : 1,
    "disable_existing_loggers" : False,
    "handlers" : {
        "comsole" : {
            "class" : "logging.StreamHandler", 
            "level": "ERROR"
        }
    },
    "root": {
        "handlers": ["console"]
    },
}