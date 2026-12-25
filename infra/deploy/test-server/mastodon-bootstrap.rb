# Test server only (bin/rails runner): owner account, the bridge's admin token, and Agora's OAuth app for linking
# members' feed accounts. Idempotent. Prints KEY=value lines for bootstrap.sh. Never prints anything else.
domain = ENV.fetch("AGORA_DOMAIN")
email = "feed-admin@#{domain}"
user = User.find_by(email: email)
unless user
  account = Account.find_local("agoraadmin") || Account.create!(username: "agoraadmin", display_name: "Agora")
  user = User.new(email: email, password: SecureRandom.hex(24), account: account, agreement: true,
                  confirmed_at: Time.now.utc, approved: true, role: UserRole.find_by(name: "Owner"))
  user.save!(validate: false)
end
user.update_columns(approved: true, confirmed_at: user.confirmed_at || Time.now.utc)
bridge = Doorkeeper::Application.find_or_create_by!(name: "Agora bridge") do |a|
  a.redirect_uri = "urn:ietf:wg:oauth:2.0:oob"
  a.scopes = "read write follow push admin:read admin:write"
end
tok = Doorkeeper::AccessToken.where(application: bridge, resource_owner_id: user.id, revoked_at: nil).first ||
      Doorkeeper::AccessToken.create!(application: bridge, resource_owner_id: user.id,
                                      scopes: "read write follow push admin:read admin:write")
agora = Doorkeeper::Application.find_or_create_by!(name: "Agora") do |a|
  a.redirect_uri = "https://#{ENV.fetch("AGORA_API_HOST", "api.#{domain}")}/v1/account/feed/callback"
  a.scopes = "read write"
end
Setting.registrations_mode = "none"
puts "MASTODON_ADMIN_TOKEN=#{tok.token}"
puts "MASTODON_OAUTH_CLIENT_ID=#{agora.uid}"
puts "MASTODON_OAUTH_CLIENT_SECRET=#{agora.secret}"
