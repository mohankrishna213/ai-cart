package org.techm.samples.config;

import java.security.Principal;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.bind.annotation.ModelAttribute;

@ControllerAdvice
public class GlobalModelAttributes {

    @ModelAttribute
    public void addRemoteUser(Model model, Principal principal) {
        if (principal != null && !"anonymousUser".equals(principal.getName())) {
            model.addAttribute("remoteUser", principal.getName());
        } else {
            model.addAttribute("remoteUser", null);
        }
    }

    @ModelAttribute
    public void addIsAdmin(Model model, Authentication authentication) {
        boolean isAdmin = false;
        if (authentication != null && authentication.isAuthenticated()) {
            isAdmin = authentication.getAuthorities().contains(new SimpleGrantedAuthority("ROLE_ADMIN"));
        }
        model.addAttribute("isAdmin", isAdmin);
    }
}
