"""Made-up values for the website's settings, for every test that needs them."""

CLIENT_ID = "123456789-madeup.apps.googleusercontent.com"
CLIENT_SECRET = "made-up-client-secret-value"
# The list of deleted accounts, where no test connects unless it says so.
LIST_URL = "postgresql://pennytrack_recorder:made-up-words@list.example/deleted"
HEALTH_KEY = "made-up-health-key-0123456789abcdef"
GOOGLE_ENVIRONMENT = {
    "PENNYTRACK_GOOGLE_CLIENT_ID": CLIENT_ID,
    "PENNYTRACK_GOOGLE_CLIENT_SECRET": CLIENT_SECRET,
}
