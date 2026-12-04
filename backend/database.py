
import logging

import mysql.connector

from config import get_mysql_config


logger = logging.getLogger(__name__)


def get_db_connection():
    try:
        return mysql.connector.connect(**get_mysql_config())

    except mysql.connector.Error as error:
        logger.error("MySQL connection failed (error code %s).", error.errno)
        return None
