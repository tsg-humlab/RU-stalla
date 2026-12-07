import sys
from django.conf import settings
from django import http
from django.core.servers import basehttp
from django.shortcuts import redirect
from django.urls import reverse, is_valid_path

from .basic.models import Address

class ErrHandle:
    """Error handling"""

    # ======================= CLASS INITIALIZER ========================================
    def __init__(self):
        # Initialize a local error stack
        self.loc_errStack = []

    # ----------------------------------------------------------------------------------
    # Name :    Status
    # Goal :    Just give a status message
    # History:
    # 6/apr/2016    ERK Created
    # ----------------------------------------------------------------------------------
    def Status(self, msg):
        """Put a status message on the standard error output"""

        print(msg, file=sys.stderr)

    # ----------------------------------------------------------------------------------
    # Name :    DoError
    # Goal :    Process an error
    # History:
    # 6/apr/2016    ERK Created
    # ----------------------------------------------------------------------------------
    def DoError(self, msg, bExit = False):
        """Show an error message on stderr, preceded by the name of the function"""

        # Append the error message to the stack we have
        self.loc_errStack.append(msg)
        # get the message
        sErr = self.get_error_message()
        # Print the error message for the user
        print("Error: {}\nSystem:{}".format(msg, sErr), file=sys.stderr)
        # Is this a fatal error that requires exiting?
        if (bExit):
            sys.exit(2)
        # Otherwise: return the string that has been made
        return "<br>".join(self.loc_errStack)

    def get_error_message(self):
        """Retrieve just the error message and the line number itself as a string"""

        arInfo = sys.exc_info()
        if len(arInfo) == 3:
            sMsg = str(arInfo[1])
            if arInfo[2] != None:
                sMsg += " at line " + str(arInfo[2].tb_lineno)
                return sMsg
        else:
            return ""

    def get_error_stack(self):
        return " ".join(self.loc_errStack)


class BlockedIpMiddleware(object):

    bot_list = ['googlebot', 'bot.htm', 'bot.com', '/petalbot', 'crawler.com', 'robot', 'crawler',
                'semrush', 'bingbot', 'check_http' ]
    debug_level = 1

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        oErr = ErrHandle()
        if self.debug_level > 2:
            oErr.Status("BlockedIpMiddleware: __call__")

        # Perform redirection if this is not a valid path and adding a slash would help
        if not is_valid_path(request.path_info) and request.path_info[-1] != "/":
            # Redirect to the same URL with a slash at the end, if it is not there already
            response = redirect(request.path_info + "/")

        else:

            # First double-check if this is okay...
            response = self.process_request(request)

            if response == None:
                # No problem: we can do what we want
                response = self.get_response(request)
            elif self.debug_level > 1:
                oErr.Status("Denying request")

        return response

    def process_request(self, request):
        oErr = ErrHandle()

        try:
            remote_host = self.get_host(request)
            remote_ip = self.get_client_ip(request)
            path = request.path            

            # Check for blocked IP
            if Address.is_blocked(remote_ip, request):
                # If need be, tell the user
                if self.debug_level > 0: 
                    oErr.Status("Blocked IP address: {}".format(remote_ip))
                # Reject this IP address
                # return http.HttpResponseForbidden('<h1>Forbidden</h1>')
                # Even better: do not return anything to the bots

                # Ignore the request
                # Doesn't work: return super(BlockedIpMiddleware).process_request(request)
                # return http.HttpResponseForbidden()
                # Try redirecting to /forbidden page
                # return redirect(reverse("forbidden"))
                return http.HttpResponseForbidden()

            if self.debug_level > 0:
               oErr.Status("Remote IP = [{}]".format(remote_ip))

            bHostOkay = (remote_host in settings.ALLOWED_HOSTS)
            if bHostOkay:
                # CUrrent debugging
                if self.debug_level > 2: 
                    oErr.Status("Host: [{}]".format(remote_host))
            else:
                # Rejecting this host
                if self.debug_level > 0:
                    oErr.Status("Rejecting host: [{}]".format(remote_host))
                return http.HttpResponseForbidden('<h1>Forbidden</h1>')

            if remote_ip in settings.BLOCKED_IPS:
                if self.debug_level > 0:
                    oErr.Status("Blocking IP: {}".format(remote_ip))
                return http.HttpResponseForbidden('<h1>Forbidden</h1>')
            else:
                # Try the IP addresses the other way around
                for block_ip in settings.BLOCKED_IPS:
                    if block_ip in remote_ip:
                        if self.debug_level > 0:
                            oErr.Status("Blocking IP: {}".format(remote_ip))
                        return http.HttpResponseForbidden('<h1>Forbidden</h1>')
                # Get the user agent
                user_agent = request.META.get('HTTP_USER_AGENT')

                if self.debug_level > 1:
                    oErr.Status("BlockedIpMiddleware: http user agent = [{}]".format(user_agent))

                if user_agent == None or user_agent == "":
                    # This is forbidden...
                    if self.debug_level > 0:
                        oErr.Status("Blocking empty user agent")
                    return http.HttpResponseForbidden('<h1>Forbidden</h1>')
                else:
                    # Check what the user agent is...
                    user_agent = user_agent.lower()
                    for bot in self.bot_list:
                        if bot in user_agent:
                            ip = request.META.get('REMOTE_ADDR')
                            if self.debug_level > 0:
                                # Print it for logging
                                msg = "blocking bot: [{}] {}: {}".format(remote_ip, bot, user_agent)
                                print(msg, file=sys.stderr)
                            # Add to blocked addresses
                            Address.add_address(remote_ip, request, "bot-like: {}".format(user_agent))
                            # # Then return forbidden
                            # return http.HttpResponseForbidden('<h1>Forbidden</h1>')
                            # Even better: do not return anything to the bots
                            return None

        except:
            msg = oErr.get_error_message()
            oErr.DoError("BlockedIpMiddleware/process_request")
        return None

    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[-1].strip()
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip

    def get_host(self, request):
        """
        Return the HTTP host using the environment or request headers. Skip
        allowed hosts protection, so may return an insecure host.
        """
        # We try three options, in order of decreasing preference.
        if settings.USE_X_FORWARDED_HOST and (
                'HTTP_X_FORWARDED_HOST' in self.META):
            host = request.META['HTTP_X_FORWARDED_HOST']
        elif 'HTTP_HOST' in request.META:
            host = request.META['HTTP_HOST']
        else:
            # Reconstruct the host, taking the part before a possible colon
            host = request.META['SERVER_NAME']

        # Strip off any colon
        host = host.split(":")[0]
        return host

    def get_port(self, request):
        """Return the port number for the request as a string."""
        if settings.USE_X_FORWARDED_PORT and 'HTTP_X_FORWARDED_PORT' in request.META:
            port = request.META['HTTP_X_FORWARDED_PORT']
        else:
            port = request.META['SERVER_PORT']
        return str(port)

