from .base import * 
from .base import MIDDLEWARE , env

#do not upload online 

DEBUG = False
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")


#http ngix hesaders

HTTPS = env.bool("HTTPS", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = HTTPS
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS

# MAIL SERVER

EMAIL_TIMEOUT = 10

#THE REALLADDRESS FOR LOG

MIDDLEWARE = ["config.middleware.RealAddress", *MIDDLEWARE]

#DEBUG RIGHTS IN THE SERER JOURNAL

LOGGING = {
    "version" : 1,
    "disable_existing_loggers" : False,
    "handlers" : {
        "console" : {
            "class" : "logging.StreamHandler", 
            "level": "ERROR"
        }
    },
    "root": {
        "handlers": ["console"]
    },
}