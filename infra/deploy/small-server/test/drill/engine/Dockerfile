# Stand-in for the chat and feed engines: same commands, ports and tables as far as the small server's scripts use them.
FROM agora/api:small
USER root
RUN useradd -m zulip && mkdir -p /home/zulip/deployments/current /opt/mastodon/bin /data && chown -R zulip /data
COPY engine.py /engine.py
COPY manage.py /home/zulip/deployments/current/manage.py
COPY rails /opt/mastodon/bin/rails
COPY bundle /usr/local/bin/bundle
COPY curl /usr/local/bin/curl
RUN chmod 755 /home/zulip/deployments/current/manage.py /opt/mastodon/bin/rails /usr/local/bin/bundle /usr/local/bin/curl && ln -s rails /opt/mastodon/bin/tootctl
WORKDIR /opt/mastodon
CMD ["python", "/engine.py"]
